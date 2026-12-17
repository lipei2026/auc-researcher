"""Planner transports. Only validated JSON actions may invoke the math tools."""
import json
import os
import sys
from urllib import request, parse, error

from .agent import PROTOCOL, MAX_TURNS, plan_local


class PlannerError(Exception):
    pass


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def chat(state, feedback):
    """Call a user-selected Chat Completions compatible endpoint, one action at a time."""
    url = os.environ.get("AUC_CHAT_URL", "")
    model = os.environ.get("AUC_MODEL", "")
    key = os.environ.get("AUC_API_KEY")
    parsed = parse.urlsplit(url)
    if not model or not parsed.hostname or parsed.username or parsed.password:
        raise PlannerError("Set AUC_MODEL and AUC_CHAT_URL (full endpoint URL without credentials).")
    if not (parsed.scheme == "https" or
            (parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"})):
        raise PlannerError("Use HTTPS or a loopback HTTP endpoint.")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    message = dict(state, validation_feedback=feedback)
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": PROTOCOL},
                     {"role": "user", "content": json.dumps(message, ensure_ascii=False)}],
    }
    req = request.Request(url, data=json.dumps(payload).encode(), headers=headers)
    try:
        with request.build_opener(NoRedirect()).open(req, timeout=45) as response:
            body = json.loads(response.read(262144))
        content = body["choices"][0]["message"]["content"]
    except error.HTTPError as e:
        raise PlannerError("Chat endpoint returned HTTP %d." % e.code) from None
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        raise PlannerError("Chat connection failed or response format invalid.") from None
    if not isinstance(content, str) or (key and key in content):
        raise PlannerError("Unsafe or missing message content.")
    return content


def drive(study, on_step=None):
    mode = study.planner
    if mode == "bridge":
        print(PROTOCOL, flush=True)
    feedback = ""
    attempts = 0
    while study.summary is None:
        attempts += 1
        if attempts > MAX_TURNS + 3:
            raise PlannerError("Request limit exceeded.")
        if mode == "local":
            action = plan_local(study)
        elif mode == "bridge":
            print(json.dumps(study.state(), ensure_ascii=False), flush=True)
            if feedback:
                print(feedback, flush=True)
            line = sys.stdin.readline(8193)
            if not line:
                raise PlannerError("Input ended before finish.")
        elif mode == "chat":
            line = chat(study.state(), feedback)
        else:
            raise PlannerError("Unknown planner.")
        try:
            if mode != "local":
                if len(line) > 8192:
                    raise ValueError("Action too long.")
                action = json.loads(line)
            study.step(action)
        except (ValueError, RecursionError) as e:
            if mode == "local":
                raise
            feedback = ("Invalid JSON." if isinstance(e, (json.JSONDecodeError, RecursionError))
                        else "Rejected: " + str(e))
            continue
        feedback = ""
        if on_step is not None:
            on_step(study.events[-1])
    return study
