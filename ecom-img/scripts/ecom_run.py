"""Durable per-workspace state. The helpers never call a generation service."""
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import uuid

from ecom_paths import (digest, encoded, inside, require, text,
                        workspace, write)
from ecom_packets import (Inputs, MISSION, TOOLS, buyer, compile_variant, design_paths,
                          merged_variants, validate_plan)
from materials import inventory
from ecom_surface import check_prompt, check_shared

FINAL = {"PASSED", "QA_FAILED", "TECHNICAL_REJECT"}
SCHEMA = """
CREATE TABLE meta (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE jobs (
    job TEXT PRIMARY KEY, fig TEXT NOT NULL, variant INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'PLANNED', revision INTEGER NOT NULL DEFAULT 0,
    qa INTEGER NOT NULL DEFAULT 0, tech INTEGER NOT NULL DEFAULT 0,
    attempt TEXT, note TEXT, problem TEXT
);
CREATE TABLE drafts (
    job TEXT, revision INTEGER, variant TEXT, body TEXT,
    PRIMARY KEY(job,revision)
);
CREATE TABLE calls (
    id TEXT PRIMARY KEY, job TEXT NOT NULL, revision INTEGER NOT NULL, started TEXT NOT NULL,
    state TEXT NOT NULL, packet_hash TEXT, source TEXT, sha TEXT, filename TEXT,
    width INTEGER, height INTEGER, review TEXT, reviewed TEXT
);
CREATE TABLE events (
    n INTEGER PRIMARY KEY, time TEXT NOT NULL, job TEXT NOT NULL, attempt TEXT,
    status TEXT NOT NULL, details TEXT NOT NULL
);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def runner_id():
    return uuid.uuid4().hex[:12]


def open_db(file, readonly=False):
    db = (sqlite3.connect(file.as_uri() + "?mode=ro", uri=True, timeout=8) if readonly
          else sqlite3.connect(file, timeout=8))
    db.row_factory = sqlite3.Row
    return db


def create(root, name, plan):
    """Publish a complete DB once. A second init never replaces previous work."""
    root = Path(root).resolve()
    work = workspace(root, name)
    figures = validate_plan(plan)
    for fig in figures.values():
        check_shared(plan, fig)
    identities = design_paths(root, work, plan)
    _, ok, missing = inventory(root, plan.get("scope"))
    require(not missing and ok, f"当前范围有 {len(missing)} 张实拍待检查，先运行 materials.py")
    target = inside(work, ".ecom/state.sqlite")
    require(not target.exists(), "工作区已有状态，使用 status 续跑或换独立目录")
    folder = inside(work, TOOLS[plan["tool"]][0])
    require(not folder.exists() or not any(folder.iterdir()), "检测到旧产物，不能用新任务覆盖")
    require(not inside(work, "REPORT.md").exists(), "已有报告，请使用新工作区")
    target.parent.mkdir(parents=True, exist_ok=True)
    rid = runner_id()
    tmp = target.with_name(rid + ".sqlite")
    db = open_db(tmp)
    try:
        db.executescript(SCHEMA)
        settings = {"run": rid, "version": 1, "plan": plan, "identity": identities,
                    "pause": None, "streak": [], "started": now(), "window_start": [0, 0]}
        db.executemany("INSERT INTO meta VALUES(?,?)", ((k, encoded(v)) for k, v in settings.items()))
        db.executemany("INSERT INTO jobs(job,fig,variant) VALUES(?,?,?)",
                       ((f"{f}-{i:02}", f, i) for f in figures
                        for i in range(1, plan.get("variants", 3) + 1)))
        db.commit()
        db.close()
        os.link(tmp, target)
    finally:
        db.close()
        tmp.unlink(missing_ok=True)


class Run:
    def __init__(self, root, name, *, readonly=False):
        self.root = Path(root).resolve()
        self.work = workspace(self.root, name)
        target = inside(self.work, ".ecom/state.sqlite")
        require(target.is_file(), "没有新版任务记录；旧目录按旧清单只读核对，不能自动补生")
        self.readonly = readonly
        self.db = open_db(target, readonly)
        self.sql = self.db.execute
        require(self.meta("version") == 1, "不支持的状态版本")
        self.plan = self.meta("plan")
        self.run = self.meta("run")
        self.figures = validate_plan(self.plan)
        self.tool = self.plan["tool"]
        self.folder, self.manifest, _ = TOOLS[self.tool]
        self.mode = self.plan.get("mode", "standard")
        self.pilots = set(self.plan.get("pilot", [])) if self.mode == "hybrid" else set()

    def __enter__(self):
        self.sql("BEGIN" if self.readonly else "BEGIN IMMEDIATE")
        return self

    def __exit__(self, kind, *_):
        try:
            if kind is None:
                self.db.commit()
            else:
                self.db.rollback()
        finally:
            self.db.close()

    def fence(self):
        # Persist the intent before touching an image. Recovery is idempotent.
        self.db.commit()
        self.sql("BEGIN IMMEDIATE")

    def file(self, name):
        return inside(self.work, ".ecom/" + name)

    def final(self, name):
        return inside(self.work, self.folder + "/" + name)

    def meta(self, key):
        return json.loads(self.sql("SELECT value FROM meta WHERE name=?", (key,)).fetchone()[0])

    def set_meta(self, key, value):
        self.sql("UPDATE meta SET value=? WHERE name=?", (encoded(value), key))

    def job(self, key):
        row = self.sql("SELECT * FROM jobs WHERE job=?", (key,)).fetchone()
        require(row is not None, "未知任务")
        return row

    def jobs(self, fig=None):
        if fig is not None:
            return self.sql("SELECT * FROM jobs WHERE fig=? ORDER BY variant", (fig,)).fetchall()
        return self.sql("SELECT * FROM jobs ORDER BY rowid").fetchall()

    def call(self, attempt):
        row = self.sql("SELECT * FROM calls WHERE id=?", (attempt,)).fetchone()
        require(row and self.job(row["job"])["attempt"] == attempt, "未知或过期的调用 ID")
        return row

    def event(self, key, state, **detail):
        job = self.job(key)
        self.sql("INSERT INTO events(time,job,attempt,status,details) VALUES(?,?,?,?,?)",
                 (now(), key, job["attempt"], state, encoded(detail)))

    def change(self, key, state, note="", problem=""):
        self.sql("UPDATE jobs SET status=?,note=?,problem=? WHERE job=?", (state, note, problem, key))
        self.sql("UPDATE calls SET state=? WHERE id=?", (state, self.job(key)["attempt"]))

    def draft(self, key, part="body"):
        job = self.job(key)
        row = self.sql("SELECT * FROM drafts WHERE job=? AND revision=?",
                       (key, job["revision"])).fetchone()
        require(row is not None, "此版本尚未冻结")
        return json.loads(row[part])

    def check_sources(self):
        require(design_paths(self.root, self.work, self.plan) == self.meta("identity"),
                "需求表或 DESIGN 已变化；先核对受影响图号，不能继续旧调用")

    def freeze_one(self, key, variant, inputs):
        job = self.job(key)
        body = compile_variant(self.plan, self.figures[job["fig"]], variant, inputs)
        revision = job["revision"] + 1
        if revision > 1:
            old = self.draft(key)
            require((old["prompt"], old["inputs"]) != (body["prompt"], body["inputs"]),
                    "没有改变构图、提示词或输入，不做盲重试")
        self.sql("INSERT INTO drafts VALUES(?,?,?,?)", (key, revision, encoded(variant), encoded(body)))
        self.sql("UPDATE jobs SET status='READY',revision=?,note='' WHERE job=?", (revision, key))
        self.event(key, "FROZEN", revision=revision)

    def freeze(self, fig, packet):
        self.check_sources()
        jobs = self.jobs(fig)
        require(jobs and all(j["status"] == "PLANNED" for j in jobs), "图号无效或已经冻结")
        require(isinstance(packet["variants"], list) and len(packet["variants"]) == len(jobs),
                "缺少当前图号的版本")
        if self.plan.get("visual"):
            # Require local authorship, not variation. Matched views can share a value.
            # Older runs without the visual brief can resume unchanged.
            missing = [j["job"] for j, v in zip(jobs, packet["variants"]) if not v.get("style")]
            require(not missing, "、".join(missing) + " 请在各版 variants 内与 layout 一起写 style。"
                    "按本版定背景、光线、图形。固定条件或对色图可逐版复用同一值。")
        inputs = Inputs(self.root, self.work, self.plan)
        for j, item in zip(jobs, merged_variants(self.plan, packet)):
            self.freeze_one(j["job"], item, inputs)
        # Identical art direction can be intentional, e.g. matching different views.
        # Compare the submitted request including ordered image content, not file names.
        requests = set()
        for job in jobs:
            body = self.draft(job["job"])
            request = (body["prompt"], tuple(item["sha256"] for item in body["inputs"]))
            require(request not in requests, "提示词和实际输入完全重复，请核对是否误派相同任务")
            requests.add(request)

    def revise(self, key, patch):
        job = self.job(key)
        require(job["status"] in ("REVISE", "TECH_EDIT", "READY"), "当前版本不允许重拟")
        self.check_sources()
        reason = text(patch["fix"], "fix", 300)
        variant = {**self.draft(key, "variant"), **patch["changes"]}
        inputs = Inputs(self.root, self.work, self.plan)
        self.freeze_one(key, variant, inputs)
        self.event(key, "REVISION", fix=reason, previous=job["attempt"])

    def schedule(self):
        rows = [r for r in self.jobs() if r["status"] not in FINAL]
        if not rows:
            return "report", []
        def group(candidates):
            return [r for r in candidates if r["fig"] == candidates[0]["fig"]][:3]

        # In-flight items after interruption are unknown until reconciled.
        for state, action in (("SAVING", "recover"), ("REJECTING", "recover"),
                              ("DOWNLOAD", "download"), ("UNRESOLVED", "reconcile")):
            if any(r["status"] == state for r in rows):
                return action, group([r for r in rows if r["status"] == state])
        running = [r for r in rows if r["status"] == "CALLING"]
        if running:
            return "collect", group(running)
        if self.meta("pause"):
            return "paused", []
        pilots = [r for r in rows if r["fig"] in self.pilots]
        if pilots or self.mode == "standard":
            rows = group(pilots or rows)
        else:
            # Defer QA only for explicitly batched work, not for an unresolved call.
            fresh = [r for r in rows if not r["qa"] and r["status"] != "SAVED"]
            rows = group(fresh or rows)
        for state, action in (("PLANNED", "freeze"), ("SAVED", "review"), ("TECH_EDIT", "revise"),
                              ("REVISE", "revise"), ("READY", "start"), ("TECH_RETRY", "start")):
            selected = [r for r in rows if r["status"] == state]
            if selected:
                return action, selected
        raise ValueError("未知状态，不能自动派发")

    def issue(self, fig):
        action, jobs = self.schedule()
        require(action == "start" and jobs[0]["fig"] == fig, "请按 status 的当前图号与操作执行")
        self.check_sources()
        inputs = Inputs(self.root, self.work, self.plan)
        result = []
        for row in jobs:
            key = row["job"]
            draft = self.draft(key)
            spec = self.figures[fig]
            check_prompt(draft["prompt"], spec["copy"])
            current = inputs.bind(self.draft(key, "variant"), spec)
            if current != draft["inputs"]:
                # Rebind the same relative inputs only after byte and role verification.
                require(len(current) == len(draft["inputs"]) and all(
                    {**old, "path": new["path"]} == new for old, new in zip(draft["inputs"], current)),
                    "冻结素材已变化，未派发")
                require(self.tool != "seedream" or not row["attempt"],
                        "Seedream 已有调用记录，不自动迁移路径")
                draft["inputs"] = current
                self.sql("UPDATE drafts SET body=? WHERE job=? AND revision=?",
                         (encoded(draft), key, row["revision"]))
                self.event(key, "PATHS_REBOUND", revision=row["revision"])
            suffix = f"direct{row['variant']:02}"
            stem = f"{fig}_{self.plan['product']}_{spec['name']}_{suffix}"
            require(not any(self.final(stem + ext).exists() for ext in (".png", ".jpg", ".jpeg")),
                    "同名成图已存在，先核对记录")
            attempt = f"{self.run}_{key.replace('-', '_')}_{runner_id()}"
            created = now()
            packet = {"attempt": attempt, "issued": created, "tool": self.tool,
                      "mission": MISSION, "platform": self.plan["platform"], "product": self.plan["product"],
                      "facts": spec.get("facts", self.plan["facts"]), **buyer(spec),
                      "ratio": spec["ratio"], "filename": stem, **draft}
            if self.tool == "imagegen":
                packet.update(referenced_image_paths=[r["path"] for r in draft["inputs"]],
                              contract="内置 image_gen 一次，仅一张，逐字 prompt，按给定路径顺序，禁用最近图片。"
                                       "产品实拍是已登记目标，允许保留同名子目录。仅回明确源路径。")
            elif self.tool == "agy":
                packet.update(ImageName="ec_" + attempt, AspectRatio=spec["ratio"],
                              ImagePaths=[r["path"] for r in draft["inputs"]],
                              contract="generate_image 一次一张，逐字 prompt，零输入不传 ImagePaths；仅回明确源路径。")
            else:
                prompt = self.file("packets/" + attempt + ".txt")
                write(prompt, draft["prompt"], replace=False)
                packet.update(prompt_file=str(prompt), output=str(self.final(stem + ".png")),
                              resolution=self.plan.get("resolution", "1K"),
                              contract="仅一次 seedream5_pro.py 执行；按输入顺序和固定输出路径。")
            path = self.file("packets/" + attempt + ".json")
            write(path, packet, replace=False)
            checksum = digest(path)
            self.sql("""INSERT INTO calls(id,job,revision,started,state,packet_hash,filename)
                        VALUES(?,?,?,?,'CALLING',?,?)""",
                     (attempt, key, row["revision"], created, checksum, stem))
            self.sql("UPDATE jobs SET status='CALLING',attempt=? WHERE job=?", (attempt, key))
            self.event(key, "CALLING", prompt_id=f"{key}-v{row['revision']}", packet_sha256=checksum)
            result.append({"job": key, "attempt": attempt, "packet": path.name, "sha256": checksum})
        return result

    def progress(self):
        return list(self.sql("SELECT COUNT(*),COUNT(reviewed) FROM calls").fetchone())

    def summary(self):
        action, jobs = self.schedule()
        states = Counter(j["status"] for j in self.jobs())
        result = {"run": self.run, "tool": self.tool, "platform": self.plan["platform"],
                  "work": self.work.name, "mode": self.mode, "total": sum(states.values()),
                  "counts": dict(states), "next": action}
        start = self.meta("window_start")
        if isinstance(start, int):
            start = [start, 0]
        since = max(x - y for x, y in zip(self.progress(), start))
        # Art direction is now visible in the control stream. Bound each segment to
        # three normal three-version groups, including retries, at a safe boundary.
        if since >= 9 and action not in ("report", "collect", "recover", "download", "reconcile"):
            result["checkpoint_due"] = since
        if self.meta("pause"):
            result["pause"] = self.meta("pause")
        if not jobs:
            return result
        fig = jobs[0]["fig"]
        result["figure"] = fig
        result["jobs"] = [j["job"] for j in jobs]
        if action in ("collect", "recover", "download", "reconcile", "review"):
            result["attempts"] = [r["attempt"] for r in jobs]
        if action == "review":
            result["packets"] = ["reviews/" + r["attempt"] + ".json" for r in jobs]
        if action in ("revise", "freeze"):
            result.update(buyer(self.figures[fig]))
        if action in ("revise", "reconcile", "download"):
            result["issues"] = {j["job"]: j["note"][:180] for j in jobs}
        if action == "revise":
            common = Counter(k for r in self.jobs(fig) if r["problem"]
                             for k in r["problem"].split(","))
            result["shared_issue"] = [k for k, v in common.items() if v >= 2]
        return result

    def checkpoint(self):
        summary = self.summary()
        write(self.file("NEXT.json"), summary)
        return summary

    def handoff(self):
        """Trim the restart contract, never attempt to clear a host's conversation."""
        self.set_meta("window_start", self.progress())
        summary = self.summary()
        snapshot = dict(summary, root=str(self.root), product=self.plan["product"],
                        brief=self.plan["brief"], identity=self.meta("identity"),
                        motivation=self.plan.get("motivation", MISSION),
                        language=self.plan["language"], unit=self.plan["unit"])
        write(self.file("HANDOFF.json"), snapshot)
        return snapshot
