"""“标题 = 文件名”功能测试：纯计划、跨格式真实写盘、撤销与 GUI 入口。

直接运行：

    python tests/test_title_feature.py

所有写盘都在临时目录的样例副本上进行，备份目录也隔离在临时目录内。
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tagforge import adapters, gui, library  # noqa: E402

SAMPLES = ROOT / "samples" / "Music"
ok = 0
fail = 0


def check(label: str, cond: bool, extra: str = "") -> None:
    global ok, fail
    if cond:
        ok += 1
        print(f"  [PASS] {label}")
    else:
        fail += 1
        print(f"  [FAIL] {label} {extra}")


def sample(ext: str) -> Path:
    """取仓库样例；.wv 用 FLAC 副本验证 APEv2 引擎路径。"""
    want = ".flac" if ext == ".wv" else ext
    return next(SAMPLES.rglob(f"*{want}"))


class MB:
    """替换 GUI 弹窗，记录调用并控制确认结果。"""

    calls: list[tuple[str, str, str]] = []
    answer = True
    asked = 0

    @classmethod
    def reset(cls, answer: bool = True) -> None:
        cls.calls = []
        cls.answer = answer
        cls.asked = 0

    @classmethod
    def _record(cls, kind: str, title: str, msg: str) -> None:
        cls.calls.append((kind, title, msg))

    @classmethod
    def showinfo(cls, title: str, msg: str, **k) -> None:
        cls._record("info", title, msg)

    @classmethod
    def showwarning(cls, title: str, msg: str, **k) -> None:
        cls._record("warn", title, msg)

    @classmethod
    def showerror(cls, title: str, msg: str, **k) -> None:
        cls._record("error", title, msg)

    @classmethod
    def askyesno(cls, title: str, msg: str, **k) -> bool:
        cls.asked += 1
        cls._record("ask", title, msg)
        return cls.answer

    @classmethod
    def last(cls, kind: str | None = None) -> str:
        for k, _title, msg in reversed(cls.calls):
            if kind is None or k == kind:
                return msg
        return ""


# --------------------------------------------------------------------------
print("[1] 计划函数（纯计算，不写盘）")
# --------------------------------------------------------------------------
items = [
    {"path": r"D:\Music\01 - Hello.World.mp3", "fields": {"title": "旧标题", "artist": "A"}},
    {"path": r"D:\Music\晴天.flac", "fields": {"title": "晴天", "album": "叶惠美"}},
    {"path": r"D:\Music\no title.mp3", "fields": {"artist": "B"}},
    {"path": r"D:\Music\中文 空格 - 歌名.ogg", "fields": {"title": "中文 空格 - 歌名", "genre": "Rock"}},
    {"path": r"D:\Music\broken.mp3", "fields": {}, "error": "ID3: bad frame"},
]
snapshot = json.dumps(items, ensure_ascii=False, sort_keys=True)
plan = library.plan_title_from_filenames(items)

check("多扩展名只去掉最后一段扩展名", plan["rows"][0]["title"] == "01 - Hello.World", plan["rows"][0]["title"])
check("已有标题不一致 → 生成 title 补丁",
      plan["changes"][0] == {"path": items[0]["path"], "patch": {"title": "01 - Hello.World"}},
      str(plan["changes"]))
check("补丁只包含 title 字段",
      [set(c["patch"]) for c in plan["changes"]] == [{"title"}, {"title"}],
      str(plan["changes"]))
check("已有标题一致 → 无补丁", plan["rows"][1]["changed"] is False and plan["rows"][1]["patch"] == {})
check("缺标题 → 用文件名补上", plan["rows"][2]["title"] == "no title" and plan["rows"][2]["changed"] is True)
check("中文/空格文件名原样保留", plan["rows"][3]["title"] == "中文 空格 - 歌名")
check("解析失败记录被跳过且带原因",
      len(plan["skipped"]) == 1 and plan["skipped"][0]["path"] == items[4]["path"]
      and "ID3" in plan["skipped"][0]["reason"], str(plan["skipped"]))
check("统计：改 2 / 不变 2 / 跳过 1",
      plan["changed"] == 2 and plan["unchanged"] == 2 and len(plan["skipped"]) == 1 and plan["total"] == 5,
      f"{plan['changed']}/{plan['unchanged']}/{len(plan['skipped'])}/{plan['total']}")
check("计划函数不修改输入数据", json.dumps(items, ensure_ascii=False, sort_keys=True) == snapshot)
check("空输入返回空计划",
      library.plan_title_from_filenames([])["changes"] == []
      and library.plan_title_from_filenames([])["unchanged"] == 0)

# --------------------------------------------------------------------------
print("\n[2] 跨格式真实写盘：只改标题、其它标签保留、可撤销")
# --------------------------------------------------------------------------
TMP = Path(tempfile.mkdtemp(prefix="tf-title-test-"))
OLD_BACKUP_DIR = library.BACKUP_DIR
try:
    integ = TMP / "integration"
    integ.mkdir()
    specs = [
        (".mp3", "第一首.测试.mp3"),
        (".flac", "02 - 第二首.flac"),
        (".m4a", "第三首.m4a"),
        (".ogg", "04.四.五.ogg"),
        (".wv", "第五首.wv"),
    ]
    paths: list[Path] = []
    for ext, name in specs:
        dst = integ / name
        shutil.copy2(sample(ext), dst)
        paths.append(dst)

    # 给每个文件一个与文件名不同的旧标题；m4a 预先设成一致，验证“不写入无变化文件”。
    for p in paths:
        new_title = p.stem if p.suffix == ".m4a" else f"旧标题 - {p.name}"
        adapters.write_tags(str(p), {"title": new_title}, mode="overwrite")
    before = {p: adapters.read_tags(str(p)) for p in paths}
    check("准备完成：5 个文件、4 个标题待改",
          sum(1 for p in paths if before[p].get("title") != p.stem) == 4)

    scanned = library.scan(str(integ), recursive=False)
    check("扫描到 5 个受支持格式", scanned["count"] == 5 and all(r["error"] is None for r in scanned["records"]),
          str(scanned["count"]))

    library.BACKUP_DIR = TMP / "backups"
    plan2 = library.plan_title_from_filenames(scanned["records"])
    check("跨格式计划：改 4、不变 1、无跳过",
          plan2["changed"] == 4 and plan2["unchanged"] == 1 and not plan2["skipped"],
          f"{plan2['changed']}/{plan2['unchanged']}/{len(plan2['skipped'])}")
    check("写盘前磁盘标题未被计划函数改动",
          all(adapters.read_tags(str(p)).get("title") == before[p].get("title") for p in paths))

    result = library.apply_changes(plan2["changes"], mode="overwrite", label="标题设为文件名")
    check("4 个文件写入成功且无失败", result["applied"] == 4 and not result["failed"] and not result["missing"],
          str(result))
    check("生成了备份", bool(result["backup"]) and (library.BACKUP_DIR / f"{result['backup']}.json").is_file())
    backup_data = json.loads((library.BACKUP_DIR / f"{result['backup']}.json").read_text(encoding="utf-8"))
    check("备份标签为“标题设为文件名”且包含 4 个文件",
          backup_data.get("label") == "标题设为文件名" and len(backup_data.get("files", [])) == 4,
          f"label={backup_data.get('label')} files={len(backup_data.get('files', []))}")

    for p in paths:
        after = adapters.read_tags(str(p))
        check(f"{p.suffix} 标题等于文件名主体（不含扩展名）", after.get("title") == p.stem,
              f"title={after.get('title')!r} stem={p.stem!r}")
        old_other = {k: v for k, v in before[p].items() if k != "title"}
        new_other = {k: v for k, v in after.items() if k != "title"}
        check(f"{p.suffix} 其它标签全部保留", new_other == old_other,
              f"old={old_other} new={new_other}")

    after_scan = library.scan(str(integ), recursive=False)
    plan3 = library.plan_title_from_filenames(after_scan["records"])
    check("再次规划：全部已一致、无变化",
          plan3["changed"] == 0 and plan3["changes"] == [] and plan3["unchanged"] == 5,
          f"{plan3['changed']}/{plan3['unchanged']}")

    undo = library.undo(result["backup"])
    check("撤销恢复 4 个文件且无失败", undo["restored"] == 4 and not undo["failed"], str(undo))
    for p in paths:
        restored = adapters.read_tags(str(p))
        check(f"{p.suffix} 撤销后旧标题与其它标签均恢复", restored == before[p],
              f"before={before[p]} after={restored}")

    # ----------------------------------------------------------------------
    print("\n[3] GUI：按钮命中、作用范围、确认、磁盘写入与暂存一致性")
    # ----------------------------------------------------------------------
    gui_dir = TMP / "gui"
    gui_dir.mkdir()
    for spec, name in zip(specs[:3], ("01 - One.mp3", "02 - Second Song.flac", "03 - Three.m4a")):
        shutil.copy2(sample(spec[0]), gui_dir / name)
    library.BACKUP_DIR = TMP / "gui-backups"

    old_mb = gui.messagebox
    gui.messagebox = MB
    root = tk.Tk()
    root.withdraw()
    app = None
    try:
        root.geometry(f"{gui.S(gui.W)}x{gui.S(gui.H)}+60+60")
        app = gui.TagForgeApp(root, str(gui_dir))
        root.update()
        app.redraw()
        root.update()

        check("GUI 扫描到 3 个文件", len(app.records) == 3, str(len(app.records)))
        btn = [(x0, y0, x1, y1, cb) for x0, y0, x1, y1, cb in app.p.hits
               if getattr(cb, "__name__", "") == "auto_title_from_filenames"]
        check("主界面已绘制“标题=文件名”按钮命中区", len(btn) == 1, str(len(btn)))
        if btn:
            x0, y0, x1, y1, _cb = btn[0]
            check("按钮位于左上工具栏且不与递归/搜索重叠",
                  x0 == gui.S(470) and x1 == gui.S(582) and y0 == gui.S(46) and y1 == gui.S(76),
                  f"{(x0, y0, x1, y1)}")
            hit_cb = app.p.find(gui.S(470 + 56), gui.S(46 + 15))
            check("按钮中心坐标可命中新功能", getattr(hit_cb, "__name__", "") == "auto_title_from_filenames")

        g_paths = [Path(r["path"]) for r in app.records]
        originals = {p: adapters.read_tags(str(p)) for p in g_paths}
        check("准备完成：3 个文件标题均与文件名不同",
              all(originals[p].get("title") != p.stem for p in g_paths))

        # 3.1 只勾选一个 → 只处理这一个，并自动写入。
        first = g_paths[0]
        app.checks = {str(first).replace("\\", "/")}
        app.redraw()
        MB.reset(answer=True)
        btn_action = app.p.find(gui.S(470 + 56), gui.S(46 + 15))
        btn_action()
        root.update()
        check("点击按钮先弹一次确认", MB.asked == 1, str(MB.asked))
        check("确认文案说明范围/数量/覆盖/备份",
              all(k in MB.last("ask") for k in ("已勾选的 1 个", "覆盖", "备份")), MB.last("ask"))
        check("只写入已勾选的 1 个文件", MB.last("info").startswith("已把 1 个文件"), MB.last("info"))
        check("第一首磁盘标题已等于文件名主体", adapters.read_tags(str(first)).get("title") == first.stem,
              str(adapters.read_tags(str(first)).get("title")))
        check("未勾选的另外两首磁盘标题未被改动",
              all(adapters.read_tags(str(p)).get("title") == originals[p].get("title") for p in g_paths[1:]))
        check("第一首其它标签保持不变",
              {k: v for k, v in adapters.read_tags(str(first)).items() if k != "title"}
              == {k: v for k, v in originals[first].items() if k != "title"})
        check("写入后自动重扫且标题显示为新值",
              app.record(str(first).replace("\\", "/")) is not None
              and app.record(str(first).replace("\\", "/"))["fields"].get("title") == first.stem)
        check("成功后暂存区没有残留 title",
              "title" not in app.staged.get(str(first).replace("\\", "/"), {}))
        backups_after_first = sorted(library.BACKUP_DIR.glob("*.json"))
        check("只生成 1 条备份", len(backups_after_first) == 1, str(len(backups_after_first)))

        # 3.2 取消勾选 → 处理当前显示的全部；已一致的跳过，只写另外两首。
        app.checks.clear()
        app.redraw()
        MB.reset(answer=True)
        app.p.find(gui.S(470 + 56), gui.S(46 + 15))()
        root.update()
        check("全部范围也先确认", MB.asked == 1, str(MB.asked))
        check("确认文案为当前显示的 2 个待改 + 1 个原本一致",
              "当前显示的 2 个文件" in MB.last("ask") and "另有 1 个" in MB.last("ask"), MB.last("ask"))
        check("结果只写 2 个并说明 1 个原本一致",
              MB.last("info").startswith("已把 2 个文件") and "另有 1 个原本已一致" in MB.last("info"),
              MB.last("info"))
        check("全部文件标题均已与文件名一致",
              all(adapters.read_tags(str(p)).get("title") == p.stem for p in g_paths))
        check("第二首其它标签保留",
              {k: v for k, v in adapters.read_tags(str(g_paths[1])).items() if k != "title"}
              == {k: v for k, v in originals[g_paths[1]].items() if k != "title"})
        check("新增 1 条备份（共 2 条）",
              len(sorted(library.BACKUP_DIR.glob("*.json"))) == 2)
        backups_after_second = sorted(library.BACKUP_DIR.glob("*.json"))

        # 3.3 再点一次 → 幂等：不确认、不写盘、不产生新备份。
        MB.reset(answer=True)
        app.p.find(gui.S(470 + 56), gui.S(46 + 15))()
        root.update()
        check("全部一致时不再弹确认", MB.asked == 0, str(MB.asked))
        check("提示当前显示的 3 个文件都已一致",
              MB.last("info") == "当前显示的 3 个文件的标题已与文件名一致。", MB.last("info"))
        check("幂等调用不新增备份",
              sorted(library.BACKUP_DIR.glob("*.json")) == backups_after_second)

        # 3.4 磁盘已一致，但界面暂存了手改标题 → 清除标题暂存，保留其它字段暂存。
        first_key = str(first).replace("\\", "/")
        app.staged[first_key] = {"title": "手改标题", "album": "保留的暂存专辑"}
        MB.reset(answer=True)
        app.p.find(gui.S(470 + 56), gui.S(46 + 15))()
        root.update()
        check("清除暂存覆盖前先确认", MB.asked == 1, str(MB.asked))
        check("确认文案说明无需写盘且只丢弃标题暂存",
              "无需写入磁盘" in MB.last("ask") and "丢弃" in MB.last("ask"), MB.last("ask"))
        check("标题暂存被清除，其它暂存字段保留",
              app.staged.get(first_key) == {"album": "保留的暂存专辑"}, str(app.staged.get(first_key)))
        check("界面当前标题回到文件名主体", app.value(app.record(first_key), "title") == first.stem)
        check("磁盘标题不受此分支影响", adapters.read_tags(str(first)).get("title") == first.stem)
        check("结果文案说明已清除 1 个文件的标题暂存",
              "已清除 1 个文件的未保存标题修改" in MB.last("info"), MB.last("info"))
        check("不新增备份", sorted(library.BACKUP_DIR.glob("*.json")) == backups_after_second)

        # 3.5 磁盘未一致 + 同时有标题/专辑暂存 → 写盘后标题暂存清除，其它暂存保留。
        adapters.write_tags(str(first), {"title": "磁盘旧标题"}, mode="overwrite")
        app.scan(str(gui_dir), preserve=True)
        app.checks = {first_key}
        app.staged[first_key] = {"title": "手动暂存标题", "album": "保留的暂存专辑"}
        app.redraw()
        MB.reset(answer=True)
        app.p.find(gui.S(470 + 56), gui.S(46 + 15))()
        root.update()
        check("存在暂存冲突时仍先确认一次", MB.asked == 1, str(MB.asked))
        check("确认文案提示未保存标题将以文件名为准",
              "有未保存的标题修改" in MB.last("ask") and "以文件名为准" in MB.last("ask"), MB.last("ask"))
        check("磁盘标题已覆盖为文件名主体", adapters.read_tags(str(first)).get("title") == first.stem)
        check("成功后只清除标题暂存，其它字段暂存保留",
              app.staged.get(first_key) == {"album": "保留的暂存专辑"}, str(app.staged.get(first_key)))
        check("界面当前标题与磁盘一致", app.value(app.record(first_key), "title") == first.stem)
        check("其它字段暂存仍未落盘",
              adapters.read_tags(str(first)).get("album") == originals[first].get("album"))
        backups_after_conflict = sorted(library.BACKUP_DIR.glob("*.json"))
        check("冲突分支成功写入仍生成备份", len(backups_after_conflict) == 3)

        # 3.6 取消确认 → 不写盘、不改暂存、不产生备份。
        adapters.write_tags(str(first), {"title": "取消测试旧标题"}, mode="overwrite")
        app.scan(str(gui_dir), preserve=True)
        app.checks = {first_key}
        app.staged[first_key] = {"title": "取消前的手改标题", "album": "取消前暂存专辑"}
        app.redraw()
        MB.reset(answer=False)
        app.p.find(gui.S(470 + 56), gui.S(46 + 15))()
        root.update()
        check("用户取消后磁盘不变", adapters.read_tags(str(first)).get("title") == "取消测试旧标题")
        check("用户取消后暂存不变",
              app.staged.get(first_key) == {"title": "取消前的手改标题", "album": "取消前暂存专辑"})
        check("用户取消后不新增备份",
              sorted(library.BACKUP_DIR.glob("*.json")) == backups_after_conflict)

        # 3.7 解析失败的行跳过。
        adapters.write_tags(str(first), {"title": first.stem}, mode="overwrite")
        app.staged.clear()
        app.scan(str(gui_dir), preserve=True)
        app.checks.clear()
        broken_path = str(gui_dir / "broken.mp3").replace("\\", "/")
        app.records.append({
            "path": broken_path, "name": "broken.mp3", "rel": "broken.mp3", "dir": "",
            "ext": ".mp3", "size": 0, "mtime": 0, "engine": "id3", "fields": {},
            "has_cover": False, "error": "ID3: bad frame",
        })
        app.redraw()
        MB.reset(answer=True)
        app.p.find(gui.S(470 + 56), gui.S(46 + 15))()
        root.update()
        check("解析失败文件不会触发写入确认", MB.asked == 0, str(MB.asked))
        check("提示中说明跳过读取失败文件",
              "当前显示的 3 个文件的标题已与文件名一致。" in MB.last("info")
              and "1 个读取失败的文件已跳过" in MB.last("info"), MB.last("info"))
    finally:
        if app is not None:
            try:
                app.staged.clear()
            except Exception:
                pass
        try:
            root.destroy()
        except Exception:
            pass
        gui.messagebox = old_mb
finally:
    library.BACKUP_DIR = OLD_BACKUP_DIR
    shutil.rmtree(TMP, ignore_errors=True)

print(f"\n通过 {ok} 项，失败 {fail} 项")
sys.exit(0 if fail == 0 else 2)
