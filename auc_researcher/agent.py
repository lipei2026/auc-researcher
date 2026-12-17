"""Research state, bounded experiment protocol, and a reproducible local policy."""
from fractions import Fraction

from .math_tools import MODES, MAX_SCAN, audit, challenge, locate, scan

PROTOCOL = """研究两个等大的组，每组正负样本均非空，得分无并列，组内 AUC 恒为 0。
目标是在指定 n 处比较三种限制，检验一个上界猜想，找参数族的临界值并复核。
n 是每组人数；a,b 为 A,B 的阳性数。排列按得分降序，大写阳性、小写阴性。
equal 表示 a=b，free 表示阳性数各自可取 1..n-1，band 表示两组阳性率在 [band,1-band]。
每轮仅返回一个 JSON 对象，含 tool、args 和一句简短中文目的 purpose（不要推理过程）。
工具和参数：
scan {"mode":"equal"} 也可选 "free" 或 "band"，用动态规划求给定 n 的精确最大值。
challenge {"mode":"free","upper":"1/4","max_n":12} 在 n=2..max_n 中反驳上界。
上界需用字符串，可用分数或小数，max_n 是 2..20 的整数。未反驳仅是有限证据。
locate {} 在 A 阴性1个、A 阳性m个、B 阴性m个、B 阳性1个的降序族中搜索目标。
audit {} 复核临界值。finish {} 结束，数值结论由工具汇总。
观察上一轮的实验结果，从 allowed 中选择最有信息量的动作。不要重复已有实验。
先测量，再提出和检验上界。如猜想失败，可换约束或修改上界。完成 required 后结束。
不要执行代码，不要提供计算结果，不要输出 Markdown。"""

MAX_TURNS = 12


def canonical(x):
    if not isinstance(x, str) or len(x) > 32 or not all(c in "0123456789./" for c in x):
        raise ValueError("Use a short decimal or fraction string.")
    try:
        return Fraction(x)
    except (ValueError, ZeroDivisionError):
        raise ValueError("Invalid fraction.") from None


def config(target="0.8", n=10, band="0.3"):
    target, band = canonical(target), canonical(band)
    if not 0 < target <= Fraction(99, 100):
        raise ValueError("Require 0 < target <= 0.99.")
    if type(n) is not int or not 2 <= n <= MAX_SCAN:
        raise ValueError("Require 2 <= n <= 20.")
    if not 0 <= band <= Fraction(n // 2, n):
        raise ValueError("No feasible band. Use 0 <= band <= floor(n/2)/n.")
    return {"target": str(target), "n": n, "band": str(band)}


class Study:
    def __init__(self, cfg, planner):
        self.cfg = config(**cfg)
        self.planner = planner
        self.events = []
        self.scans = {}
        self.checks = []
        self.threshold = self.audit = self.summary = None

    def required(self):
        missing = ["scan:" + name for name in MODES if name not in self.scans]
        if not self.checks:
            missing.append("challenge")
        if self.threshold is None:
            missing.append("locate")
        if self.audit is None:
            missing.append("audit")
        return missing

    def allowed(self):
        if self.summary is not None:
            return []
        missing = self.required()
        if not missing:
            return ["challenge", "finish"] if len(self.checks) < 4 else ["finish"]
        tools = ["scan"] if len(self.scans) < len(MODES) else []
        if self.scans and len(self.checks) < 4:
            tools.append("challenge")
        if "free" in self.scans and self.threshold is None:
            tools.append("locate")
        if self.threshold is not None and self.audit is None:
            tools.append("audit")
        return tools

    def state(self):
        # Only the experiment and results enter a planner prompt, never keys or files.
        return {"config": self.cfg, "required": self.required(), "allowed": self.allowed(),
                "history": self.events}

    def record(self):
        return {"schema": 1, "planner": self.planner, "config": self.cfg,
                "events": self.events, "summary": self.summary}

    def step(self, command):
        if len(self.events) >= MAX_TURNS:
            raise ValueError("Turn budget exhausted.")
        if not isinstance(command, dict) or set(command) != {"tool", "args", "purpose"}:
            raise ValueError("Exactly tool, args, purpose are required.")
        tool, args, purpose = (command[k] for k in ("tool", "args", "purpose"))
        if tool not in self.allowed() or not isinstance(args, dict):
            raise ValueError("Tool unavailable or invalid args. Check allowed.")
        if (not isinstance(purpose, str) or not purpose.strip() or len(purpose) > 180
                or not purpose.isprintable()):
            raise ValueError("A short one-line purpose is required.")
        keys = {"scan": {"mode"}, "challenge": {"mode", "upper", "max_n"}}.get(tool, set())
        if set(args) != keys:
            raise ValueError("Unexpected or missing argument.")
        mode = args.get("mode")
        if keys and mode not in MODES:
            raise ValueError("Bad mode.")
        band, target = Fraction(self.cfg["band"]), Fraction(self.cfg["target"])
        if tool == "scan":
            if mode in self.scans:
                raise ValueError("Already scanned. Check required.")
            obs = scan(self.cfg["n"], mode, band)
            self.scans[mode] = obs
        elif tool == "challenge":
            upper, size = canonical(args["upper"]), args["max_n"]
            if not 0 <= upper <= 1 or type(size) is not int or not 2 <= size <= MAX_SCAN:
                raise ValueError("Upper bound or scan size outside budget.")
            params = dict(mode=mode, upper=str(upper), max_n=size)
            if any(item["args"] == params for item in self.checks):
                raise ValueError("This bound has already been checked.")
            obs = challenge(mode, upper, size, band)
            self.checks.append({"args": params, "verdict": obs["verdict"]})
        elif tool == "locate":
            obs = self.threshold = locate(target)
        elif tool == "audit":
            obs = self.audit = audit(target, self.threshold["minimum_m"])
        else:
            obs = self.summary = {
                "maxima_at_n": {k: self.scans[k]["best"]["global"] for k in MODES},
                "minimum_m": self.threshold["minimum_m"],
                "probes": len(self.threshold["trace"]),
                "enumerated": sum(r["enumeration"]["rankings"] for r in self.audit.values()
                                  if r["enumeration"] is not None),
                "checks": self.checks,
            }
        self.events.append({"step": len(self.events) + 1, "action": command, "result": obs})
        return obs


def plan_local(study):
    """Deterministic backup. Challenges follow observed optima, not stored numbers."""
    def action(tool, purpose, **args):
        return {"tool": tool, "args": args, "purpose": purpose}

    scans = study.scans
    if "equal" not in scans:
        return action("scan", "固定两组阳性率相同，测量最大总体 AUC。", mode="equal")
    if not study.checks:
        upper = scans["equal"]["best"]["global"]
        return action("challenge", "尝试把等阳性率的上界推广到仅等规模的组。",
                      mode="free", upper=upper, max_n=study.cfg["n"])
    if "free" not in scans:
        return action("scan", "在相同规模下，放开两组阳性数并寻找最优排列。", mode="free")
    if "band" not in scans and study.checks[0]["verdict"] == "refuted":
        return action("scan", "推广失败，限制阳性率差异，量化新的上界。", mode="band")
    if study.threshold is None:
        return action("locate", "在互补构造族中定位第一次达标的 m。")
    if study.audit is None:
        return action("audit", "复核临界点两侧，预算允许时逐一枚举。")
    if "band" not in scans:
        return action("scan", "比较限制阳性率的对照组。", mode="band")
    if len(study.checks) == 1:
        return action("challenge", "检验限定阳性率时观测到的上界能否推广到其他规模。",
                      mode="band", upper=scans["band"]["best"]["global"],
                      max_n=min(MAX_SCAN, study.cfg["n"] + 2))
    return action("finish", "按精确计算结果汇总，区分有限验证和一般证明。")


def replay(data):
    """Recompute every observation. No network or model is used during replay."""
    if not isinstance(data, dict) or not isinstance(data.get("events"), list):
        raise ValueError("Invalid record.")
    if data.get("schema") != 1 or not isinstance(data.get("config"), dict):
        raise ValueError("Unknown schema or configuration.")
    if set(data["config"]) != {"target", "n", "band"}:
        raise ValueError("Bad configuration.")
    if data.get("planner") not in ("local", "bridge", "chat"):
        raise ValueError("Unknown planner.")
    study = Study(data["config"], data["planner"])
    for event in data["events"]:
        if not isinstance(event, dict):
            raise ValueError("Bad event.")
        study.step(event.get("action"))
        if event != study.events[-1]:
            raise ValueError("Mismatch at step %d." % len(study.events))
    if not study.summary or study.record() != data:
        raise ValueError("Incomplete run or inconsistent summary.")
    return study
