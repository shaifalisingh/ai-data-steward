"""Runs the Flask glossary/search UI. python scripts/run_web.py [--port 5050]"""
import argparse

from web.app import app

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=5050)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    app.run(debug=args.debug, port=args.port, host="0.0.0.0")
