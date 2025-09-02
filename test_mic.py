import speech_recognition as sr
r = sr.Recognizer()
print("Available mics:", sr.Microphone.list_microphone_names())
try:
    with sr.Microphone() as src:
        r.adjust_for_ambient_noise(src, duration=1)
        print("Recording 3s...")
        audio = r.record(src, duration=3)
    print("Recognition:", r.recognize_google(audio))
except Exception as e:
    print("Mic test failed:", e)