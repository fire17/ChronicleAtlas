"""Public readings, staged exclusively in a temporary debug build."""
from pathlib import Path
from tempfile import TemporaryDirectory
from speech.multilingual import examples,FILES

dest=Path("android/app/src/debug/assets/language")
dest.mkdir(parents=True,exist_ok=False)
with TemporaryDirectory() as tmp:
    for locale in FILES:
        clips=examples(Path(tmp),locale,offset=58 if locale=="he_il" else 18,count=12)
        for i,(_,x) in enumerate(clips):
            (dest/f"{locale[:2]}-{i}.f32").write_bytes(x.astype("<f4").tobytes())
