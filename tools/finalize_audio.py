"""Join locally synthesized chunks and derive real WAV segment timings."""
import json
import wave
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
manifest_path=ROOT/"dataset/manifest.json"
manifest=json.loads(manifest_path.read_text())
jobs=json.loads((ROOT/"dataset/audio-jobs.json").read_text())
audio_dir=ROOT/"dataset/audio"
audio_dir.mkdir(exist_ok=True)
count=0
for job in jobs:
    chunks=[ROOT/"runtime/tts"/(job["slug"]+f"-{i}.wav") for i in range(len(job["segments"]))]
    if not all(p.is_file() for p in chunks): continue
    meeting_path=ROOT/job["record"]
    meeting=json.loads(meeting_path.read_text())
    elapsed=0
    target=audio_dir/(job["slug"]+".wav")
    with wave.open(str(chunks[0]),"rb") as first: params=first.getparams()
    with wave.open(str(target),"wb") as combined:
        combined.setparams(params)
        for i,chunk in enumerate(chunks):
            with wave.open(str(chunk),"rb") as part:
                if part.getparams()[:3]!=params[:3]: raise ValueError("Inconsistent audio format.")
                frames=part.readframes(part.getnframes())
                duration=part.getnframes()/part.getframerate()
            meeting["segments"][i]["start_seconds"]=round(elapsed,3)
            combined.writeframes(frames)
            elapsed+=duration
            meeting["segments"][i]["end_seconds"]=round(elapsed,3)
            combined.writeframes(b"\0"*int(params.framerate*.5)*params.nchannels*params.sampwidth)
            elapsed+=.5
    meeting_path.write_text(json.dumps(meeting,indent=2),encoding="utf-8")
    metadata=next(m for m in manifest["meetings"] if m["id"]==job["meeting_id"])
    metadata["audio"]="dataset/audio/"+target.name
    metadata["duration_seconds"]=round(elapsed,3)
    count+=1
manifest["counts"]["audio"]=count
manifest_path.write_text(json.dumps(manifest,indent=2),encoding="utf-8")
print(f"Finalized {count} synthetic meeting WAV files with measured timestamps.")
