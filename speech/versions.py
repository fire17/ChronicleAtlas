"""Immutable upstream revisions, sizes and blob IDs (SHA256 for LFS files)."""

WHISPER = {
    "tiny": ("d90ca5fe260221311c53c58e660288d3deb8d356", {
        "config.json": (2249, "3baa18e2b321a2f489614607852a729fcd516480"),
        "model.bin": (75538270, "dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1"),
        "tokenizer.json": (2203239, "7818adb6de9fa3064d3ff81226fdd675be1f6344"),
        "vocabulary.txt": (459861, "c9074644d9d1205686f16d411564729461324b75"),
    }),
    "base": ("ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66", {
        "config.json": (2309, "867cf1a0fece1394e01d55e287ba2f09a577c046"),
        "model.bin": (145217532, "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9"),
        "tokenizer.json": (2203239, "7818adb6de9fa3064d3ff81226fdd675be1f6344"),
        "vocabulary.txt": (459861, "c9074644d9d1205686f16d411564729461324b75"),
    }),
    "small": ("536b0662742c02347bc0e980a01041f333bce120", {
        "config.json": (2370, "e5047537059bd8f182d9ca64c470201585015187"),
        "model.bin": (483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
        "tokenizer.json": (2203239, "7818adb6de9fa3064d3ff81226fdd675be1f6344"),
        "vocabulary.txt": (459861, "c9074644d9d1205686f16d411564729461324b75"),
    }),
    "large-v3": ("edaa852ec7e145841d8ffdb056a99866b5f0a478", {
        "config.json": (2394, "75336feae814999bae6ccccdecf177639ffc6f9d"),
        "model.bin": (3087284237, "69f74147e3334731bc3a76048724833325d2ec74642fb52620eda87352e3d4f1"),
        "preprocessor_config.json": (340, "931c77a740890c46365c7ae0c9d350ba3cca908f"),
        "tokenizer.json": (2480617, "3a5e2ba63acdcac9a19ba56cf9bd27f185bfff61"),
        "vocabulary.json": (1068114, "0adcd01e7c237205d593b707e66dd5d7bc785d2d"),
    }),
    "turbo": ("0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf", {
        "config.json": (2263, "0351d1d6870005e865747b781b5d7c23ea0459cd"),
        "model.bin": (1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
        "preprocessor_config.json": (340, "931c77a740890c46365c7ae0c9d350ba3cca908f"),
        "tokenizer.json": (2710337, "17456db595adc78a973f97d69d8cb50bc87c0b1c"),
        "vocabulary.json": (1068114, "0adcd01e7c237205d593b707e66dd5d7bc785d2d"),
    }),
    "ivrit-turbo": ("72ad623a37947395efcc3933132353790e5a12f5", {
        "config.json": (1405, "e9c208d0326070a8ad2aa4b54805ef99d9cd98b0"),
        "model.bin": (1617884968, "db2a2265aa012c16c7db9edda3d699c99f984efdd3f2e22a72a8ce7e9720f3a2"),
        "preprocessor_config.json": (357, "3f567c1115178e9fd2e1ef818dca934e22ca0c85"),
        "tokenizer.json": (2710337, "17456db595adc78a973f97d69d8cb50bc87c0b1c"),
        "vocabulary.json": (1068114, "0adcd01e7c237205d593b707e66dd5d7bc785d2d"),
    }),
}

REPOSITORIES = {
    "turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
    "ivrit-turbo": "ivrit-ai/whisper-large-v3-turbo-ct2"
}
