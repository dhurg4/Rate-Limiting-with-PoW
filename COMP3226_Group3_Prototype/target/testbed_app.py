from fastapi import FastAPI
from pydantic import BaseModel
import time

app = FastAPI(title="Protected Target App")

class LoginRequest(BaseModel):
    username: str
    password: str

@app.get("/api/health")
def health_check():
    return {"status": "ok"}

@app.post("/api/login")
def login(payload: LoginRequest):
    # Simulate realistic database/password-hashing work (50ms)
    # This makes DDoS/brute-force CPU exhaustion visible in benchmarks
    time.sleep(0.05) 
    return {"message": f"Authenticated {payload.username}"}
