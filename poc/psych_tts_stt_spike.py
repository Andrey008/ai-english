import time, wave, subprocess, json, sys
from pathlib import Path
from piper import PiperVoice
from piper.config import SynthesisConfig
V=Path("voices"); O=Path("results/psych_audio")
S={
 "ru_pure":("ru_RU-irina-medium",None,"Здравствуйте. Мне кажется, у меня проблемы с родителями, они постоянно вмешиваются в мою жизнь."),
 "uk_pure":("uk_UA-ukrainian_tts-medium",2,"Добрий день. Мені здається, у мене проблема з батьками, вони постійно втручаються в моє життя."),
 "uk_surzh":("uk_UA-ukrainian_tts-medium",1,"Ну, тобто, сколько вже часу це відбувається? Ви сказали, що вообще не можете з ними говорити."),
 "ru_with_uk":("ru_RU-denis-medium",None,"Да, я понимаю. Ну, тобто, это давно уже длится, где-то года два, наверное."),
}
for k,(v,spk,t) in S.items():
    voice=PiperVoice.load(V/f"{v}.onnx")
    t0=time.perf_counter()
    with wave.open(str(O/f"{k}.wav"),"wb") as w:
        voice.synthesize_wav(t.lower() if v.startswith("uk_UA-ukr") else t,w,syn_config=SynthesisConfig(speaker_id=spk) if spk is not None else None)
    print(k,"tts",round(time.perf_counter()-t0,2),"s")
