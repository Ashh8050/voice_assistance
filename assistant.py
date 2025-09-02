import os
import time
import webbrowser
import requests
import schedule
import smtplib
from datetime import datetime
import speech_recognition as sr
import pyttsx3
import google.generativeai as genai
from dotenv import load_dotenv
import traceback
import ast
import json

# Load keys - try .env first, then .evn, and accept GOOGLE_API_KEY fallback
load_dotenv()               # loads .env if present
load_dotenv('.evn')         # load your existing file if you prefer keeping the name .evn
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
WEATHER_API_KEY = os.getenv("WEATHER_API_KEY")

# Configure Gemini only if key present
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)
    preferred_model = os.getenv("GEMINI_MODEL") or "gemini-pro"
    try:
        model = genai.GenerativeModel(preferred_model)
    except Exception as e:
        print("Failed to load preferred model:", preferred_model, e)
        # Try to list available models and pick a sensible fallback
        try:
            available = genai.list_models()
            print("Available models (raw):", available)
            model = None
            if available:
                # try a few candidates from the returned list
                first = available[0]
                candidate = getattr(first, "name", first)
                try:
                    model = genai.GenerativeModel(candidate)
                    print("Using fallback model:", candidate)
                except Exception as e2:
                    print("Fallback model also failed:", candidate, e2)
            if model is None:
                print("No usable generative model found; Gemini calls will be skipped.")
        except Exception as e2:
            print("Could not list models:", e2)
            model = None
else:
    print("No Gemini API key found. Set GOOGLE_API_KEY or GEMINI_API_KEY in .env/.evn.")
    model = None

engine = pyttsx3.init()
recognizer = sr.Recognizer()

def speak(text):
    print("Assistant:", text)
    engine.say(text)
    engine.runAndWait()

def listen():
    try:
        with sr.Microphone() as source:
            print("Listening...")
            recognizer.adjust_for_ambient_noise(source, duration=0.5)
            audio = recognizer.listen(source, timeout=5, phrase_time_limit=6)
        try:
            query = recognizer.recognize_google(audio)
            print("You said:", query)
            return query
        except sr.UnknownValueError:
            return ""
        except sr.RequestError as e:
            print("Speech recognition service error:", e)
            return ""
    except sr.WaitTimeoutError:
        print("Microphone timeout waiting for phrase.")
        return ""
    except AttributeError as e:
        # Could be PyAudio / microphone backend missing
        print("Microphone unavailable:", e)
        speak("Microphone not available. Please type your command.")
        try:
            return input("Type command: ")
        except Exception:
            return ""
    except Exception as e:
        print("Unexpected listen() error:", e)
        print(traceback.format_exc())
        return ""

def fallback_parse(user_text: str):
    text = (user_text or "").lower()
    if "time" in text:
        return {"intent": "time", "parameters": {}}
    if "date" in text:
        return {"intent": "date", "parameters": {}}
    if "weather" in text:
        parts = text.split()
        city = "London"
        if "in" in parts:
            try:
                city = parts[parts.index("in") + 1]
            except Exception:
                city = "London"
        return {"intent": "weather", "parameters": {"city": city}}
    if any(g in text for g in ("hi", "hello", "hii", "hiii")):
        return {"intent": "greet", "parameters": {}}
    if "exit" in text or "quit" in text:
        return {"intent": "exit", "parameters": {}}
    return {"intent": "unknown", "parameters": {}}

def parse_intent(user_text: str):
    """Use Gemini to extract intent + params"""
    if model is None:
        print("Gemini model not configured; using local fallback parser.")
        return fallback_parse(user_text)

    prompt = f"""
    You are an intent parser for a voice assistant.
    Convert the user request into JSON with fields: intent, parameters.
    Example: "Set a reminder tomorrow at 9am" ->
    {{"intent": "set_reminder", "parameters": {{"time": "2025-09-03 09:00", "text": "reminder"}}}}
    User input: "{user_text}"
    """

    try:
        response = model.generate_content(prompt)
        raw = getattr(response, "text", None)
        if not raw:
            print("Gemini returned empty response; using fallback parser.")
            return fallback_parse(user_text)

        raw = raw.strip()

        if raw.startswith("{"):
            try:
                return ast.literal_eval(raw)
            except Exception:
                try:
                    return json.loads(raw)
                except Exception:
                    print("Failed to parse Gemini JSON:", raw)
                    return fallback_parse(user_text)
        else:
            print("Unexpected Gemini format; using fallback parser.")
            return fallback_parse(user_text)
    except Exception as e:
        print("Gemini error:", e)
        print(traceback.format_exc())
        print("Falling back to local parser.")
        return fallback_parse(user_text)

# ---- Action Functions ----
def handle_intent(intent, params):
    if intent == "greet":
        speak("Hello! How can I help you?")
    elif intent == "time":
        speak(datetime.now().strftime("The time is %I:%M %p"))
    elif intent == "date":
        speak(datetime.now().strftime("Today is %A, %B %d, %Y"))
    elif intent == "search_web":
        query = params.get("query", "")
        if query:
            webbrowser.open(f"https://www.google.com/search?q={query}")
            speak(f"Searching the web for {query}")
    elif intent == "weather":
        city = params.get("city", "London")
        url = f"http://api.openweathermap.org/data/2.5/weather?q={city}&appid={WEATHER_API_KEY}&units=metric"
        resp = requests.get(url).json()
        if "main" in resp:
            temp = resp["main"]["temp"]
            speak(f"The temperature in {city} is {temp}°C")
        else:
            speak("Sorry, I could not fetch weather.")
    elif intent == "set_reminder":
        reminder_text = params.get("text", "reminder")
        remind_time = params.get("time", None)
        speak(f"Reminder set for {remind_time}: {reminder_text}")
        schedule.every(1).minutes.do(lambda: speak(f"Reminder: {reminder_text}"))
    elif intent == "send_email":
        to = params.get("to", "")
        body = params.get("body", "")
        try:
            server = smtplib.SMTP("smtp.gmail.com", 587)
            server.starttls()
            server.login("your_email@gmail.com", "your_app_password")
            server.sendmail("your_email@gmail.com", to, body)
            server.quit()
            speak("Email sent successfully.")
        except Exception as e:
            speak("Failed to send email.")
            print(e)
    elif intent == "exit":
        speak("Goodbye!")
        raise SystemExit
    else:
        speak("Sorry, I didn’t understand that.")

# ---- Main Loop ----
if __name__ == "__main__":
    speak("Advanced Voice Assistant ready with Gemini.")
    while True:
        try:
            schedule.run_pending()
            text = listen()
            if text:
                parsed = parse_intent(text)
                # defensive: ensure parsed dict shape
                intent = parsed.get("intent") if isinstance(parsed, dict) else "unknown"
                params = parsed.get("parameters", {}) if isinstance(parsed, dict) else {}
                handle_intent(intent, params)
            time.sleep(0.5)
        except SystemExit:
            raise
        except Exception as e:
            print("Unhandled error in main loop:", e)
            print(traceback.format_exc())
            # optionally speak minimal info:
            try:
                speak("An error occurred. Check console for details.")
            except Exception:
                pass
