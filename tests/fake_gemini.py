"""A tiny fake Gemini API server for tests, so they run offline and use no quota.

It answers like Gemini's generateContent endpoint:
- "quiz" in the message      -> asks to call the quiz_master tool
- "notes" in the message     -> asks to call the study_notes tool
- after a tool result        -> a tutor reply that includes the tool's output
- otherwise                  -> a reply saying how many user turns it can see (proves memory)
- model "gemini-busy" answers 503 "high demand", "gemini-missing" answers 404, and
  "gemini-slow" takes 5 seconds: used to test switching to a fallback model
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def _reply(req: dict) -> dict:
    contents = req.get("contents", [])
    system = json.dumps(req.get("systemInstruction", ""))
    tools = json.dumps(req.get("tools", []))
    parts = contents[-1].get("parts", []) if contents else []
    text = " ".join(p.get("text", "") for p in parts)
    user_turns = sum(1 for c in contents if c.get("role") == "user" and any("text" in p for p in c.get("parts", [])))

    if "You write practice quizzes" in system:
        return {"text": "### Questions\n1. FAKE QUESTION\n### Answer key (for the tutor only)\n1. FAKE ANSWER"}
    if "concise study notes" in system:
        return {"text": "FAKE NOTES"}
    if any("functionResponse" in p for p in parts):
        name = next(p["functionResponse"]["name"] for p in parts if "functionResponse" in p)
        return {"text": f"Here you go (from {name})."}
    if "quiz" in text.lower() and "quiz_master" in tools:
        return {"functionCall": {"name": "quiz_master", "args": {"request": "test topic, beginner, 1 question"}}}
    if "notes" in text.lower() and "study_notes" in tools:
        return {"functionCall": {"name": "study_notes", "args": {"request": "everything we covered"}}}
    return {"text": f"FAKE TUTOR sees {user_turns} user message(s). Latest: {text}"}


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if "gemini-slow" in self.path:
            time.sleep(5)
        if "gemini-missing" in self.path:
            data = json.dumps({"error": {"code": 404, "message": "models/gemini-missing is not found.",
                                         "status": "NOT_FOUND"}}).encode()
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if "gemini-busy" in self.path:
            data = json.dumps({"error": {"code": 503, "message": "This model is currently experiencing high demand.",
                                         "status": "UNAVAILABLE"}}).encode()
            self.send_response(503)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        payload = {"candidates": [{"content": {"role": "model", "parts": [_reply(body)]}, "finishReason": "STOP"}],
                   "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1, "totalTokenCount": 2}}
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def start(port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
