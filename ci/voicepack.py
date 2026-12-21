"""Exercise exactly the weights selected by the phone on an ephemeral CPU runner."""
import concurrent.futures
import hashlib
import json
import time
from pathlib import Path
import subprocess
import tempfile

import numpy as np
import sherpa_onnx as so

def fetch(row):
    name, size, wanted, url = row
    subprocess.run(["curl","-fsSL","--retry","4","--proto","=https","--proto-redir","=https","--max-filesize",str(size),url,"-o",name], check=True)
    with open(name,"rb") as f:
        assert Path(name).stat().st_size == size and hashlib.file_digest(f,"sha256").hexdigest()==wanted
    print("Verified",name,size, flush=True)

def synth(voice, phrase):
    wav=subprocess.check_output(["espeak-ng","-s","140","-v",voice,"--stdout",phrase])
    raw=subprocess.check_output(["ffmpeg","-v","error","-i","-","-ar","16000","-ac","1","-f","f32le","-"],input=wav)
    return np.frombuffer(raw,dtype="<f4")

if __name__=="__main__":
    import os
    manifest=json.loads(Path("android/app/src/main/assets/voicepack.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            list(pool.map(fetch,manifest))
        pcm=np.concatenate([synth("en-us+m3","We should meet in the park on Saturday morning."),np.zeros(16000,np.float32),synth("en-gb+f3","I will bring some water for everyone.")])
        diar=so.OfflineSpeakerDiarization(so.OfflineSpeakerDiarizationConfig(
            segmentation=so.OfflineSpeakerSegmentationModelConfig(pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model="segments.onnx")),
            embedding=so.SpeakerEmbeddingExtractorConfig(model="speaker.onnx"),
            clustering=so.FastClusteringConfig(num_clusters=-1,threshold=0.5)))
        turns=diar.process(pcm).sort_by_start_time()
        for turn in turns: print(turn.start,turn.end,turn.speaker)
        assert turns
        for token,segment in [(False,False),(True,False),(False,True)]:
            asr=so.OfflineRecognizer.from_whisper(
                encoder="encoder.onnx",decoder="decoder.onnx",tokens="tokens.txt",language="",
                task="transcribe",num_threads=2,enable_token_timestamps=token,enable_segment_timestamps=segment)
            stream=asr.create_stream()
            stream.accept_waveform(16000,pcm)
            before=time.monotonic()
            asr.decode_stream(stream)
            out=stream.result
            print("Decode",token,segment,"seconds",round(time.monotonic()-before,3),flush=True)
            print(out.text)
            assert out.text.strip()
            print("Token coverage",len(out.tokens),len(out.timestamps),len(getattr(out,"durations",[])))
            print("Lossless token join","".join(out.tokens)==out.text)
            print("Segments",{k:getattr(out,k) for k in dir(out) if k.startswith("segment")})
            del stream,asr
