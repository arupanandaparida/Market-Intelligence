#!/usr/bin/env python3
"""
Quick setup script for AI Stock Intelligence Platform.
Run: python setup.py
"""
import subprocess, sys, os

def run(cmd):
    print(f"\n$ {cmd}")
    subprocess.run(cmd, shell=True, check=True)

def check(cmd, name):
    try:
        subprocess.run(cmd, shell=True, check=True, capture_output=True)
        print(f"  ✓ {name} found")
        return True
    except:
        print(f"  ✗ {name} NOT found")
        return False

print("""
╔══════════════════════════════════════════════════════╗
║     AI Stock Intelligence Platform — Setup           ║
╚══════════════════════════════════════════════════════╝
""")

# Check tools
print("Checking prerequisites...")
has_docker = check("docker --version", "Docker")
has_pip    = check("pip --version", "pip")

if not has_pip:
    print("ERROR: pip required. Install Python first.")
    sys.exit(1)

# Install Python deps
print("\n📦 Installing Python dependencies...")
run("pip install -r requirements.txt")

# Start DB + Redis
if has_docker:
    print("\n🐳 Starting PostgreSQL + Redis via Docker...")
    run("docker-compose up -d")
    print("  Waiting for PostgreSQL to be ready...")
    import time; time.sleep(3)
else:
    print("""
⚠️  Docker not found. You need to run PostgreSQL and Redis manually.
    Or install Docker Desktop: https://www.docker.com/products/docker-desktop/

    Alternative (without Docker):
    - PostgreSQL: https://www.postgresql.org/download/
    - Redis: https://redis.io/download/
    Then update DATABASE_URL in your .env file.
""")

# Create .env
if not os.path.exists(".env"):
    print("\n📝 Creating .env from template...")
    import shutil
    shutil.copy(".env.example", ".env")
    print("  Created .env — EDIT IT and add your KITE_API_KEY!")
else:
    print("\n  .env already exists, skipping.")

print("""
╔══════════════════════════════════════════════════════╗
║  Setup complete! Here's what to do next:             ║
║                                                      ║
║  1. Edit .env file — add your Kite API keys          ║
║                                                      ║
║  2. Run the backend:                                 ║
║     uvicorn backend.main:app --reload                ║
║                                                      ║
║  3. Open frontend in browser:                        ║
║     frontend/index.html  (just double-click it)      ║
║                                                      ║
║  4. API docs at: http://localhost:8000/docs          ║
║                                                      ║
║  Note: If you don't have Kite tokens yet,            ║
║  it will fall back to Yahoo Finance (free, delayed)  ║
╚══════════════════════════════════════════════════════╝
""")
