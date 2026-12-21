# Speech components and attribution

The worker fetches these model files only on an explicit request. The source repository contains no model binaries, speaker recordings, voice profiles or output transcripts.

| Component | Origin | Terms and notices |
|---|---|---|
| Whisper multilingual model weights | [OpenAI Whisper](https://github.com/openai/whisper), CTranslate2 conversion from [SYSTRAN](https://huggingface.co/Systran) | [MIT, OpenAI](licenses/Whisper-MIT.txt) |
| faster-whisper | [SYSTRAN](https://github.com/SYSTRAN/faster-whisper) | [MIT, SYSTRAN](licenses/Faster-Whisper-MIT.txt) |
| pyannote segmentation 3.0 | [Upstream model](https://huggingface.co/pyannote/segmentation-3.0), ONNX conversion distributed by [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-segmentation-models) | [MIT, CNRS](licenses/Segmentation-MIT.txt) as packaged with the ONNX conversion |
| WeSpeaker VoxCeleb ResNet34 | [WeSpeaker](https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34), ONNX export from [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) per [WeSpeaker’s weights documentation](https://github.com/wenet-e2e/wespeaker/blob/master/docs/pretrained.md#model-license). The model card lists [Apache 2.0](licenses/Apache-2.0.txt). |
| sherpa-onnx | [k2-fsa](https://github.com/k2-fsa/sherpa-onnx) | [Apache 2.0](licenses/Apache-2.0.txt) |
| eSpeak NG in CI | [eSpeak NG project](https://github.com/espeak-ng/espeak-ng) | [GPL 3 or later](https://github.com/espeak-ng/espeak-ng/blob/master/COPYING). A separate test command generates synthetic speech on the runner. Its voices and recordings are not distributed. |

The WeSpeaker team created the ResNet34 speaker model trained on the [VoxCeleb](https://mm.kaist.ac.kr/datasets/voxceleb/) corpus. The worker reads the sherpa-onnx ONNX export unchanged. The GitHub release paths above are the public conversion releases. The original Hugging Face repositories may have additional access steps for their own downloads. The Python ASR adapter uses the public, immutable converted model revisions in [versions.py](versions.py). Its model set differs from the mobile model pack. The retained segmentation license is from the [upstream conversion script](https://github.com/k2-fsa/sherpa-onnx/blob/master/scripts/pyannote/segmentation/run.sh).

### Public reader evaluation

The optional [reader experiment](readers.py) uses selected, short passages of [LibriSpeech test-clean](https://www.openslr.org/12/) by Vassil Panayotov, Guoguo Chen, Daniel Povey and Sanjeev Khudanpur, ICASSP 2015, licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Original FLACs and references come from [JinchuanTian’s public dataset packaging](https://huggingface.co/datasets/JinchuanTian/librispeech-test-clean-plain-tts/tree/4ce3c2c3808c492a9b0761f7cd704b74e7c494f7). The runner trims and rescales clips, mixes turns and in the stress case adds noise, filtering and overlap. It keeps only aggregate metrics. The scripts contain public utterance IDs and file digests so the selection can be audited.

The [entry and departure challenge](room_entries.py) uses different readers from the clean and other LibriSpeech validation sets. It uses the same authors and [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) terms. The [OpenSLR packaging](https://huggingface.co/datasets/openslr/librispeech_asr/tree/71cacbfb7e2354c4226d01e70d77d5fca3d04ba1) supplies the original recordings and anonymous grouping fields. The runner excludes the previous test reader IDs, trims and rescales excerpts, simulates departure, phone-bandwidth interruptions, noise and AAC compression, and reports only aggregate timing and identity errors. There is no distribution of voices, personal names, text, inferred profiles or the remixed signals.

The [selective review trial](selective_trial.py) adds previously unused recordings from [LibriSpeech train-clean-100](https://huggingface.co/datasets/openslr/librispeech_asr/tree/71cacbfb7e2354c4226d01e70d77d5fca3d04ba1/clean/train.100) under those same terms. Temporary public reader mixes have added start offsets, background noise, fading, guest filtering and AAC encoding. The trial reports aggregate activity and assignment statistics. It uses no transcript or speaker name.

### Optional native comparison

[NVIDIA's Nemotron 3 Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization) model card lists [OpenMDW 1.1](https://openmdw.ai/license/1-1/). The optional comparison downloads its unmodified Q8 GGUF and uses the official [NeMo-Speech.cpp v0.3.1](https://github.com/NVIDIA/NeMo-Speech.cpp/releases/tag/v0.3.1) binary on a temporary GitHub runner. Neither file is distributed here.

### Voice-support validation

[Hey Lemon, streaming dictation ASR](https://huggingface.co/datasets/hey-lemon/streaming-dictation-asr/tree/1aa347ee84acd5f8c83e8d0e23532c2e170062b6), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The authors [document consent](https://github.com/heylemon-ai/streaming-dictation-asr/blob/main/docs/DATASET.md) for releasing the in-house readings. The runner splits selected quiet, fan-noise and whispered English recordings plus generated non-speech into fixed windows for a signal-quality test. No voice matching, identification or transcription is performed on this corpus. Its third-party recordings and outputs are excluded. The separate speaker comparison uses the public LibriSpeech material described above.

### Multilingual ASR validation

[Google FLEURS](https://huggingface.co/datasets/google/fleurs/tree/70bb2e84b976b7e960aa89f1c648e09c59f894dd) by Alexis Conneau and colleagues, [FLEURS, 2022](https://arxiv.org/abs/2205.12446), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The benchmark uses recorded Hebrew, Arabic (ar_eg) and US English read speech. The authors describe purpose-collected, validated native-speaker readings for speech technology. Individual consent forms are not part of the public documentation reviewed. Our test uses the published ASR purpose only and performs no speaker recognition, profiling or enrollment. The mixed probes concatenate clips with pauses. All audio and references stay in temporary runner storage and the report contains aggregate errors only.

### Optional transcription candidates

The [Mobius Labs conversion of multilingual Whisper large-v3-turbo](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo) is listed as MIT. The [ivrit.ai Hebrew fine-tune in CTranslate2 format](https://huggingface.co/ivrit-ai/whisper-large-v3-turbo-ct2) is listed as [Apache 2.0](licenses/Apache-2.0.txt). Each comes from its original, pinned Hugging Face repo. Selecting the Hebrew specialist requires an explicit Hebrew language override.

### Two-voice separation

[Alibaba Speech Lab, MossFormer2 SS 16K](https://huggingface.co/alibabasglab/MossFormer2_SS_16K), [ClearerVoice-Studio](https://github.com/modelscope/ClearerVoice-Studio). The optional experiment loads [iazShadow’s dynamic-length ONNX conversion](https://huggingface.co/iazShadow/mossformer2-ss-16k-onnx/tree/291614c7539242b840e9662f18f8b2d551255461), under [Apache 2.0](licenses/Apache-2.0.txt). This is a converted model, with dynamic audio length and adjusted position embedding handling. The worker does not change or distribute its weights.

### Alternative encoders and activity evidence

The [frontend diagnostic](speaker_geometry.py) compares the phone's pinned VoxCeleb ResNet34 to [WeSpeaker ResNet293 LM](https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet293-LM) and their [earlier conversion files](https://huggingface.co/csukuangfj/speaker-embedding-models/tree/a8055d6daef723a6a4ecf4de233708575bf4994f). The same [WeSpeaker pretrained model terms](https://github.com/wenet-e2e/wespeaker/blob/master/docs/pretrained.md#model-license) and VoxCeleb attribution above apply. The diagnostic uses [kaldi-native-fbank](https://github.com/csukuangfj/kaldi-native-fbank) under Apache 2.0 on the runner.

The optional [encoder comparison](embedding_bench.py) loads the following unmodified ONNX exports into the local runner. No model binaries are redistributed.

- [3D-Speaker CAM++ zh_en common advanced](https://modelscope.cn/models/iic/speech_campplus_sv_zh_en_16k-common_advanced), iic and [3D-Speaker](https://github.com/modelscope/3D-Speaker) contributors. The [publisher metadata](https://www.modelscope.cn/api/v1/models/iic/speech_campplus_sv_zh_en_16k-common_advanced) lists [Apache License 2.0](licenses/Apache-2.0.txt). Conversion from the [sherpa-onnx model release](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models).
- [TitaNet-S](https://catalog.ngc.nvidia.com/orgs/nvidia/nemo/models/titanet_small/1.19.0), NVIDIA. The NGC model card specifies the [NeMo Toolkit license](https://github.com/NVIDIA/NeMo/blob/v1.19.0/LICENSE), [Apache License 2.0](licenses/Apache-2.0.txt). The [pinned ONNX conversion](https://huggingface.co/csukuangfj/speaker-embedding-models/blob/7829dca2f727a909e19d85983779c16db91a8f98/nemo_en_titanet_small.onnx) supplies a published LFS SHA-256. Its source model version is unspecified by the conversion repository.
- [Silero VAD](https://github.com/snakers4/silero-vad) from Silero Team, [MIT](https://github.com/snakers4/silero-vad/blob/master/LICENSE), used through the installed [faster-whisper VAD adapter](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/vad.py).

### Arabic transcription research

The optional [Arabic comparison](arabic.py) uses Omar10lfc's [Arabic small INT8](https://huggingface.co/Omar10lfc/whisper-small-arabic-ct2-int8) and [Arabic large-v3-turbo INT8](https://huggingface.co/Omar10lfc/whisper-large-v3-turbo-arabic-ct2-int8). Both model cards specify [Apache License 2.0](licenses/Apache-2.0.txt). The runner copies each published feature extractor configuration into the format required by faster-whisper and leaves model weights unchanged. The model cards report a Common Voice benchmark. Training overlap with our development tests has not been ruled out.

### FASTDIAR streaming research

The optional CPU trial loads the upstream [Microsoft FASTDIAR v0.1.0 source](https://github.com/microsoft/fastdiar/tree/e7f9bbccf98865216f48a04868d74f1d53c8734e) under the [MIT license](licenses/FASTDIAR-MIT.txt), including the [Palabra.ai ReDimNet2 notice](licenses/FASTDIAR-NOTICE.txt). It verifies the [official small checkpoint](https://github.com/microsoft/fastdiar/releases/tag/v0.1.0) against the release asset's full SHA-256 and requests a local weights-only load. The release is distributed by the project. No separate model license was identified in the release notes. Neither weights nor third-party implementation are redistributed by Chronicle Atlas. The additional CPU packages, including the Silero VAD wheel, are specified in [fast-requirements.txt](fast-requirements.txt).

### Public room recording evaluation

[AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/overview.shtml), AMI Consortium and the University of Edinburgh, [CC BY 4.0](https://groups.inf.ed.ac.uk/ami/corpus/license.shtml). The project publishes a [participant consent form](https://groups.inf.ed.ac.uk/ami/corpus/ami_consent_form_081004.pdf) describing voluntary participation and later research access. The trial relies on the officially released research corpus and does not inspect individual forms. It uses the [diarization-specific SDM packaging](https://huggingface.co/datasets/diarizers-community/ami/tree/8cdaae2eaf968f3b000b6eb1204ab9b8db006ed0/sdm) and the associated [AMI diarization setup](https://github.com/pyannote/AMI-diarization-setup). The trial crops fixed-duration excerpts, maps speaker references to local temporary IDs, and reports interval statistics. No names, text, recordings, embeddings or per-person results are published.

### Environmental background trial

The [natural interference check](signal_environment.py) uses David Snyder, Guoguo Chen and Daniel Povey’s [MUSAN, OpenSLR 17](https://www.openslr.org/17/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [pinned mirror](https://huggingface.co/datasets/bilguun/musan-noise/tree/d179de7b0c6adf58bf295495b481386b8fdb97c1/noise/free-sound) includes [background annotations](https://huggingface.co/datasets/bilguun/musan-noise/blob/d179de7b0c6adf58bf295495b481386b8fdb97c1/noise/free-sound/ANNOTATIONS) and the [public domain source notice](https://huggingface.co/datasets/bilguun/musan-noise/blob/d179de7b0c6adf58bf295495b481386b8fdb97c1/noise/free-sound/LICENSE) for this FreeSound subset. The runner crops separate excerpts, adjusts level and mixes them with the LibriSpeech clips described above. Ambient recordings may contain incidental background voices. No clips or derived audio are redistributed.

### Independent interruption evaluation

The [joint local confirmation test](region_joint.py) adds a disjoint [LibriSpeech test-other](https://www.openslr.org/12/) evaluation under the same [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) terms for Panayotov, Chen, Povey and Khudanpur. The [pinned OpenSLR release](https://huggingface.co/datasets/openslr/librispeech_asr/tree/71cacbfb7e2354c4226d01e70d77d5fca3d04ba1/other/test) supplies the records. The test excludes the earlier test-clean IDs, trims and scales excerpts, simulates interruptions and room reflections, and uses [the same frozen separator and attribution](https://github.com/fire17/ChronicleAtlas/tree/5a8a330b3558b29de8dc077c0b389f24f20d1174/acoustics). Only aggregate counts and timings are reported.

### Optional Hebrew language pack

The Android app can fetch the int8 sherpa-onnx files for [Zipformer2 66M Streaming Hebrew](https://huggingface.co/thewh1teagle/zipformer2-66m-streaming-he) by Yakov Kolani, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [ivrit.ai mirror](https://huggingface.co/ivrit-ai/zipformer2-66m-streaming-he/tree/ee769a2a13b887f91572eec349458bfb0fe79e7a/sherpa-onnx) supplies the unmodified files in [the pinned manifest](../android/app/src/main/assets/hebrew.json). Downloads are optional and independent of the application package. The app resamples microphone data and estimates word groups from the output token stream. Neither the model author nor the mirror endorses this application.
