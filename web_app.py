"""Loopback-only browser workbench for the same service used by MCP."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import mimetypes
import os
import re
import secrets
import socket
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from dotenv import load_dotenv
from pydantic import ValidationError

from site_context import ai, questions, placement_media
from site_context.dataset import Dataset
from site_context.models import Meeting, Observation, PlacementRequest, Project, Segment, Requirement
from site_context.service import SiteService
from site_context.store import Store

ROOT=Path(__file__).resolve().parent
DEMO_PROJECT = "home-lab-v1"


class Workbench:
    def __init__(self,root=ROOT,database=None):
        self.root=root
        self.dataset=Dataset(root)
        self.service=SiteService(Store(database or root/"runtime/site-context.sqlite3"))
        self.dataset.seed(self.service)
        self.csrf=secrets.token_urlsafe(32)

    def settings(self):
        return ai.configuration()

    def bootstrap(self):
        return {"csrf":self.csrf,"settings":self.settings(),"manifest":self.dataset.manifest,
                "scenarios":self.dataset.scenarios,"projects":self.service.store.all("project"),
                "requirements":self.service.store.all("requirement"),
                "demo_project_id":DEMO_PROJECT,
                "home_lab":self.dataset.home_lab.get("kit") if self.dataset.home_lab else None}

    def post(self,path,body):
        service=self.service
        if path == "/api/verify-material-placement":
            request = placement_media.MediaPlacementRequest.model_validate(body)
            return service.run("verify_material_placement", lambda: placement_media.verify(service, request))
        if path=="/api/scenario": return self.dataset.execute(body["scenario_id"])
        if path=="/api/evaluate": return self.dataset.evaluate()
        if path=="/api/settings":
            provider=body.get("provider", "gemini")
            if provider not in ai.PROVIDER_KEYS: raise ValueError("Choose Gemini, OpenAI, or Anthropic Claude.")
            model=body.get("model","").strip()
            if len(model)>100 or not re.fullmatch(r"[A-Za-z0-9._:-]*",model): raise ValueError("Invalid model ID.")
            variable=ai.PROVIDER_KEYS[provider]
            if body.get("clear_key"): os.environ.pop(variable,None)
            if body.get("api_key"):
                key=body["api_key"].strip()
                if len(key)>1000 or any(ch.isspace() for ch in key): raise ValueError("Invalid API key format.")
                os.environ[variable]=key
            os.environ["SITE_CONTEXT_PROVIDER"]=provider
            os.environ["SITE_CONTEXT_MODEL"]=model or (ai.DEFAULT_MODELS["anthropic"] if provider=="anthropic" else "")
            return self.settings()
        if path=="/api/ask":
            request=questions.AskRequest.model_validate(body)
            if not request.question.strip(): raise ValueError("Enter a project question.")
            service.project(request.project_id)
            if request.image_base64 and request.video_base64:
                raise ValueError("Attach one photo or one video per question.")
            # Fail on bad shipment IDs before spending tokens on an upload.
            if request.shipment_id and request.shipment_id not in {s.shipment_id for s in service.project(request.project_id).shipments}:
                raise ValueError("Unknown shipment for this project.")
            def answer():
                requirements = [r.model_dump() for r in service.requirements(request.project_id)]
                photo = None
                if request.video_base64:
                    photo = self.inspect_and_save_video(request.video_base64, requirements)
                elif request.image_base64:
                    photo = self.inspect_and_save(request.image_base64, request.mime_type, requirements)
                return questions.ask(service, request.project_id, request.question, photo,
                                     request.asset_id, request.location_id, request.purpose, request.shipment_id, request.check_type)

            return service.run("ask_project", answer)
        if path=="/api/project":
            project=Project.model_validate(body["project"])
            return service.run("import_project",lambda:service.import_project(project))
        if path=="/api/requirement":
            requirement=Requirement.model_validate(body["requirement"])
            return service.run("import_requirement",lambda:service.import_requirement(requirement))
        if path=="/api/meeting":
            meeting=Meeting.model_validate(body["meeting"])
            return service.run("ingest_meeting",lambda:service.ingest_meeting(meeting))
        if path=="/api/reconcile":
            observations=[Observation.model_validate(o) for o in body["observations"]]
            return service.run("reconcile_delivery",lambda:service.reconcile(body["project_id"],body["shipment_id"],observations))
        if path=="/api/placement":
            observation=PlacementRequest.model_validate(body["observation"])
            return service.run("check_placement",lambda:service.placement(body["project_id"],observation))
        if path=="/api/decisions":
            return service.run("find_decisions",lambda:service.decisions(body["project_id"],body["asset_id"],body.get("topic") or None))
        if path=="/api/extract-meeting":
            if body.get("synthetic") is not True: raise ValueError("Synthetic transcripts only.")
            segments=[Segment.model_validate(s) for s in body["segments"]]
            return service.run("extract_meeting_decisions",lambda:ai.extract_meeting(body["meeting_id"],body["project_id"],body["occurred_at"],segments))
        if path=="/api/photo":
            return self.inspect_and_save(body["image_base64"],body["mime_type"])
        raise ValueError("Unknown operation.")

    def inspect_and_save(self,image_base64,mime_type,requirements=None):
        result=self.service.run("inspect_photo",lambda:ai.inspect_photo(image_base64,mime_type,requirements))
        if result.get("observation"):
            raw=base64.b64decode(image_base64,validate=True)
            extension={"image/png":".png","image/jpeg":".jpg","image/webp":".webp"}[mime_type]
            self.save_observation_media(result, raw, hashlib.sha256(raw).hexdigest(), extension,
                                        "whole submitted photo", "image_path")
        return result

    def inspect_and_save_video(self, video_base64, requirements):
        ai.settings()
        raw = placement_media.decode_evidence(video_base64, "video/mp4")
        frames = placement_media.video_views(raw)
        digest = hashlib.sha256(raw).hexdigest()
        result = self.service.run("inspect_video", lambda: ai.inspect_video_frames(frames, digest, requirements))
        if result.get("observation"):
            self.save_observation_media(result, raw, digest, ".mp4", "sampled video frames", "video_path")
        return result

    def save_observation_media(self, result, raw, digest, extension, locator, path_key):
        relative = f"runtime/uploads/{digest}{extension}"
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.is_file():
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
                temporary = Path(temp.name)
                try:
                    temp.write(raw)
                    temp.close()
                    temporary.replace(path)
                finally:
                    temporary.unlink(missing_ok=True)
        result["observation"]["source"] = {"document_id": relative, "locator": locator}
        result[path_key] = relative

    def asset(self,relative):
        path=(self.root/relative).resolve()
        public=[self.root/"web",self.root/"dataset/evidence",self.root/"dataset/plans",self.root/"dataset/documents",
                self.root/"dataset/audio",self.root/"dataset/projects",self.root/"dataset/meetings",self.root/"runtime/uploads",self.root/"samples"]
        if not any(path.is_relative_to(p.resolve()) for p in public): raise ValueError("This file is not a public test asset.")
        if not path.is_file(): raise FileNotFoundError("Source asset not found.")
        if path.suffix.lower() not in {".html",".js",".css",".json",".png",".jpg",".webp",".pdf",".wav",".mp4",".mov",".svg"}:
            raise ValueError("Unsupported asset type.")
        return path


def handler_for(app):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass

        def allowed_host(self):
            return self.headers.get("Host") in {f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"}

        def send(self,status,content,mime="application/json",extra_headers=None):
            if isinstance(content,(bytes,bytearray)):
                raw=bytes(content)
            elif mime=="application/json":
                raw=json.dumps(content).encode("utf-8")
            else:
                raw=content.encode("utf-8") if isinstance(content,str) else content
            self.send_response(status)
            self.send_header("Content-Type",mime + ("; charset=utf-8" if mime.startswith("text/") or mime=="application/json" else ""))
            self.send_header("Content-Length",str(len(raw)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self'; script-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'")
            for key,value in (extra_headers or {}).items(): self.send_header(key,value)
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if not self.allowed_host(): return self.send(403,{"error":"Use the loopback URL printed by the server."})
            path=unquote(urlparse(self.path).path)
            if path=="/api/bootstrap": return self.send(200,app.bootstrap())
            if path=="/api/health": return self.send(200,{"status":"ok"})
            try:
                relative="web/index.html" if path=="/" else (path[7:] if path.startswith("/files/") else "web/"+path.lstrip("/"))
                asset=app.asset(relative)
                raw=asset.read_bytes()
                mime=mimetypes.guess_type(str(asset))[0] or "application/octet-stream"
                byte_range=self.headers.get("Range")
                if byte_range and asset.suffix.lower() in {".wav",".pdf",".mp4",".mov"}:
                    match=re.fullmatch(r"bytes=(\d+)-(\d*)",byte_range)
                    if not match: return self.send(416,b"",mime,{"Content-Range":f"bytes */{len(raw)}"})
                    first=int(match[1]); last=min(int(match[2]) if match[2] else len(raw)-1,len(raw)-1)
                    if first>last or first>=len(raw): return self.send(416,b"",mime,{"Content-Range":f"bytes */{len(raw)}"})
                    return self.send(206,raw[first:last+1],mime,{"Content-Range":f"bytes {first}-{last}/{len(raw)}","Accept-Ranges":"bytes"})
                self.send(200,raw,mime,{"Accept-Ranges":"bytes"})
            except FileNotFoundError: self.send(404,{"error":"File not found."})
            except ValueError as error: self.send(403,{"error":str(error)})

        def do_POST(self):
            origin=self.headers.get("Origin")
            allowed_origins={f"http://127.0.0.1:{self.server.server_port}",f"http://localhost:{self.server.server_port}"}
            if not self.allowed_host() or (origin and origin not in allowed_origins) or self.headers.get("X-CSRF-Token")!=app.csrf:
                return self.send(403,{"error":"Invalid local request. Reload the workbench."})
            try:
                length=int(self.headers.get("Content-Length","0"))
                if length<=0 or length>28_000_000: return self.send(413,{"error":"Request exceeds the prototype limit."})
                if self.headers.get("Content-Type","").split(";")[0]!="application/json": return self.send(415,{"error":"Send JSON."})
                body=json.loads(self.rfile.read(length))
                if not isinstance(body,dict): raise ValueError("Expected a JSON object.")
                result=app.post(urlparse(self.path).path,body)
                self.send(200,result)
            except ValidationError as error:
                self.send(400,{"error":"Input does not match the required record format.","details":[{"field":".".join(map(str,e["loc"])),"message":e["msg"]} for e in error.errors(include_input=False,include_context=False)]})
            except (ValueError,KeyError,TypeError) as error: self.send(400,{"error":str(error)})
            except Exception: self.send(500,{"error":"The operation failed. No approval or receipt was recorded."})
    return Handler


class WorkbenchHTTPServer(ThreadingHTTPServer):
    def server_bind(self):
        if os.name == "nt":
            self.allow_reuse_address = False
            self.allow_reuse_port = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main():
    parser=argparse.ArgumentParser(description="Local Site Context web testing interface")
    parser.add_argument("--port",type=int,default=8766)
    parser.add_argument("--open",action="store_true")
    args=parser.parse_args()
    load_dotenv(ROOT/".env",override=False)
    app=Workbench()
    try:
        server = WorkbenchHTTPServer(("127.0.0.1", args.port), handler_for(app))
    except OSError as error:
        parser.exit(1, f"Could not open port {args.port}: {error}. Stop the previous workbench before restarting, or choose another --port.\n")
    url=f"http://127.0.0.1:{args.port}"
    print(f"Site Context testing interface: {url}",flush=True)
    print("Local only. Fixture checks need no API key. Paid AI calls require an explicit action.",flush=True)
    if args.open: threading.Timer(.5,lambda:webbrowser.open(url)).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()


if __name__=="__main__": main()
