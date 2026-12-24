# -*- coding: utf-8 -*-
"""
旺來台股情報站 搬家到 F:\Claude\台股情報站（2026-12-24）
由舊位置的 watchdog.py 在 Windows 上原生執行（看到 .migrate_go 才跑）。
步驟：停掉舊守護 → 複製（跳過壞掉的 .git）→ 改路徑 → 看門狗排程改指向新位置 → 啟動新守護。
舊資料夾一律不刪，只留一個 .migrated 記號。
"""
import os
import shutil
import socket
import subprocess
import sys
import time
import datetime

SRC_ROOT = r"D:\APP"
DST_ROOT = r"F:\Claude\台股情報站"
SITE = "旺來新聞站"
DIRS = ["旺來新聞站", "研究報告", "_wl_data_clone", "_wl_main_repo", "旺來圖卡", "旺來宣傳影片"]
FILES = ["情報站排程_新版指令_20則新聞.txt"]
HERE_OLD = os.path.join(SRC_ROOT, SITE)
LOG = os.path.join(DST_ROOT, "搬家紀錄.txt")


def log(msg):
    line = "[%s] %s" % (datetime.datetime.now().isoformat(timespec="seconds"), msg)
    try:
        os.makedirs(DST_ROOT, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def lock_free():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "nt":
            s.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", -5), 1)
        s.bind(("127.0.0.1", 47831))
        return True
    except OSError:
        return False
    finally:
        s.close()


def ignore_for(src_dir):
    def ign(d, names):
        out = []
        if os.path.normcase(os.path.abspath(d)) == os.path.normcase(os.path.join(SRC_ROOT, SITE)):
            out += [n for n in names if n in (".git", ".push_stop", ".migrate_go", ".migrated", ".push_request")]
        return out
    return ign


def patch(path, pairs):
    try:
        with open(path, encoding="utf-8", newline="") as f:
            s = f.read()
    except Exception:
        return
    t = s
    for a, b in pairs:
        t = t.replace(a, b)
    if t != s:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(t)
        log("patched " + path)


def main():
    log("migration start")
    # 1. 停掉舊守護
    open(os.path.join(HERE_OLD, ".push_stop"), "w").close()
    for _ in range(40):
        if lock_free():
            break
        time.sleep(3)
    log("old daemon stopped" if lock_free() else "WARN old daemon still holds lock")
    # 2. 複製
    for d in DIRS:
        s = os.path.join(SRC_ROOT, d)
        if not os.path.exists(s):
            log("skip missing " + d)
            continue
        t0 = time.time()
        try:
            shutil.copytree(s, os.path.join(DST_ROOT, d), dirs_exist_ok=True, ignore=ignore_for(s))
        except shutil.Error as e:  # D 槽有讀不到的壞檔：跳過、記下來，其他照常搬
            bad = [x[0] for x in (e.args[0] if e.args else [])]
            log("copied %s with %d unreadable files skipped: %s" % (d, len(bad), "; ".join(bad[:30])))
        log("copied %s (%.0fs)" % (d, time.time() - t0))
    for fn in FILES:
        if os.path.exists(os.path.join(SRC_ROOT, fn)):
            shutil.copy2(os.path.join(SRC_ROOT, fn), os.path.join(DST_ROOT, fn))
    for fn in (".push_stop", ".migrate_go", ".migrated"):
        try:
            os.remove(os.path.join(DST_ROOT, SITE, fn))
        except OSError:
            pass
    # 3. 改路徑
    pairs = [(r"D:\APP\旺來新聞站", DST_ROOT + "\\" + SITE), (r"D:\APP\研究報告", DST_ROOT + r"\研究報告"),
             (r"D:\\APP\\旺來新聞站", (DST_ROOT + "\\" + SITE).replace("\\", "\\\\")),
             (r"D:\\APP\\研究報告", (DST_ROOT + r"\研究報告").replace("\\", "\\\\"))]
    for rel in (r"旺來新聞站\sync_reports.py", r"研究報告\README.md", r"研究報告\_排程\情報站主更新.md",
                r"研究報告\_排程\盤前快訊.md", "情報站排程_新版指令_20則新聞.txt"):
        patch(os.path.join(DST_ROOT, rel), pairs)
    # 4. 看門狗排程改指向新位置
    exe = sys.executable
    if exe.lower().endswith("python.exe") and os.path.exists(exe[:-10] + "pythonw.exe"):
        exe = exe[:-10] + "pythonw.exe"
    wd = os.path.join(DST_ROOT, SITE, "watchdog.py")
    r = subprocess.run(["schtasks", "/change", "/tn", "WanglaiPushWatchdog", "/tr", '"%s" "%s"' % (exe, wd)],
                       capture_output=True, text=True, creationflags=0x08000000)
    log("schtasks change rc=%s %s %s" % (r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()))
    # 5. 啟動新守護
    newhere = os.path.join(DST_ROOT, SITE)
    subprocess.Popen([exe, os.path.join(newhere, "push_daemon.py"), "--reloaded"], cwd=newhere,
                     creationflags=0x08000000 | 0x00000008, close_fds=True)
    log("new daemon started at " + newhere)
    with open(os.path.join(HERE_OLD, ".migrated"), "w", encoding="utf-8") as f:
        f.write("moved to %s at %s\n" % (newhere, datetime.datetime.now().isoformat(timespec="seconds")))
    log("migration done")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log("migration FAILED: %r" % e)
