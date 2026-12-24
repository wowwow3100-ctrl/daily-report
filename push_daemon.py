# -*- coding: utf-8 -*-
"""
旺來新聞站 · 推送守護精靈 (push_daemon.py)
=============================================
跑在使用者 PC 背景, 監聽 D:\\APP\\旺來新聞站\\.push_request, 看到就自動 git push。
複製自生命線 App 的推送精靈模式 (2026-09-19), 守同樣的護欄。

互動檔 (都在本資料夾):
  .push_request   ← 觸發檔 (內容第一行=commit subject, 其餘=body)
  .push_result    → 結果 JSON {status, commit_hash, output, error, files, ts}
  .push_heartbeat → 每輪寫一次 (timestamp + PID), 證明還活著
  .push_paused    ← 放著就暫停 (自己建/刪)
  logs/push_daemon.log → 完整 log

安全護欄:
  - 改動 > 30 檔 → 拒推
    (例外: commit subject 以 "bulk:" 開頭 → 上限放寬到 2000 檔,
     給排程任務/大批量補檔用; 敏感檔檢查照常)
  - *.xlsx / *.xls / *.bak / .env / secrets/ 改動 → 拒推
  - branch 不是 main → 拒推
  - 30 秒內只准推 1 次
  - 推前自動清 .git lock
"""
import os
import time
import json
import subprocess
import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
REQ       = os.path.join(HERE, ".push_request")
RESULT    = os.path.join(HERE, ".push_result")
HEARTBEAT = os.path.join(HERE, ".push_heartbeat")
PAUSE     = os.path.join(HERE, ".push_paused")
LOGDIR    = os.path.join(HERE, "logs")
LOG       = os.path.join(LOGDIR, "push_daemon.log")

POLL_SEC       = 5
RATE_LIMIT_SEC = 30
MAX_FILES      = 30
BAD_SUFFIX     = (".xlsx", ".xls", ".bak", ".env")
GIT_AUTHOR     = ["-c", "user.email=wowwow3100@gmail.com", "-c", "user.name=wowwow3100-ctrl"]

_last_push_ts = 0.0


def log(msg):
    try:
        os.makedirs(LOGDIR, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (datetime.datetime.now().isoformat(timespec="seconds"), msg))
    except Exception:
        pass


ALT_REPO = os.path.join(os.path.dirname(HERE), "_wl_main_repo_f")


def git_env():
    """原本的 .git 壞了會改用上一層 _wl_main_repo 的乾淨 .git（工作檔還是這個資料夾）。"""
    g = os.path.join(ALT_REPO, ".git")
    if os.path.isdir(g):
        return dict(os.environ, GIT_DIR=g, GIT_WORK_TREE=HERE)
    return None


SLOW_GIT = 600   # 2026-12-22：硬碟忙的時候 git 掃 2500 個檔會超過 180 秒，被砍掉就誤報失敗


def git(args, timeout=None):
    if timeout is None:
        timeout = SLOW_GIT if args and args[0] in ("status", "add", "reset", "commit") else 180
    try:
        p = subprocess.run(["git"] + args, cwd=HERE, capture_output=True, env=git_env(),
                           text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           creationflags=(0x08000000 if os.name == "nt" else 0))
        return p.returncode, (p.stdout or ""), (p.stderr or "")
    except Exception as e:
        return 1, "", "subprocess error: %s" % e


def write_result(d):
    try:
        d["ts"] = datetime.datetime.now().isoformat(timespec="seconds")
        with open(RESULT, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log("write_result failed: %s" % e)


def clear_locks(min_age=120):
    """清掉卡住的 git 鎖檔。2026-12-14 改：也清 _wl_main_repo 的（git 實際用的是那份），
    而且只清放了 min_age 秒以上沒動的，避免踩到正在跑的 git。"""
    dirs = [os.path.join(HERE, ".git")]
    if os.path.isdir(os.path.join(ALT_REPO, ".git")):
        dirs.append(os.path.join(ALT_REPO, ".git"))
    for d in dirs:
        for name in ("index.lock", "HEAD.lock"):
            p = os.path.join(d, name)
            try:
                age = time.time() - os.path.getmtime(p)
            except OSError:
                continue
            if age < min_age:
                log("lock %s only %.0fs old, left alone" % (p, age))
                continue
            try:
                os.remove(p)
                log("cleared stale %s (%.0fs old)" % (p, age))
            except OSError as e:
                log("could not clear %s: %s" % (p, e))


def repair_main_git():
    """.git 壞了：在上一層 clone 一份乾淨的 _wl_main_repo，之後 git 都改用它（舊 .git 不動、工作檔不動）。"""
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    parent = os.path.dirname(HERE)
    url = "https://github.com/wowwow3100-ctrl/daily-report.git"
    try:
        if os.path.exists(ALT_REPO):
            os.replace(ALT_REPO, ALT_REPO + "_broken_" + stamp)
        p = subprocess.run(["git", "clone", "--depth", "50", "--branch", "main", "--single-branch", "--no-checkout", url, ALT_REPO],
                           cwd=parent, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
                           creationflags=(0x08000000 if os.name == "nt" else 0))
        if p.returncode != 0:
            log("repair clone failed: %s" % (p.stderr or "")[-300:])
            return False
        rr, _, re_ = git(["reset", "-q"])
        log("switched to clean repo %s; reset rc=%s %r" % (ALT_REPO, rr, re_[-200:]))
        return rr == 0
    except Exception as e:
        log("repair_main_git error: %s" % e)
        return False


def changed_files():
    idx = os.path.join(ALT_REPO, ".git", "index") if git_env() else os.path.join(HERE, ".git", "index")
    if not os.path.exists(idx) or os.path.exists(os.path.join(HERE, ".push_repair")):
        try:
            os.remove(os.path.join(HERE, ".push_repair"))
        except OSError:
            pass
        if not repair_main_git():
            return None, "repo repair failed"
    rc, out, err = git(["status", "--porcelain"])
    if rc != 0:
        rc2, out2, err2 = git(["status", "--porcelain", "--untracked-files=no"])
        log("git status rc=%s err=%r out=%r | retry rc=%s err=%r" % (rc, err[-300:], out[-300:], rc2, err2[-300:]))
        if rc2 != 0 and rc in (3221225478, -1073741818):
            # 0xC0000006 讀檔失敗（通常是 .git/index 壞掉）：把 index 改名，從 HEAD 重建一份，工作檔不動
            try:
                bad = os.path.join(HERE, ".git", "index")
                if os.path.exists(bad):
                    os.replace(bad, bad + ".bad_%d" % int(time.time()))
                rr, _, re_ = git(["reset", "-q"])
                log("index rebuilt rc=%s %r" % (rr, re_[-200:]))
                if rr != 0:
                    repair_main_git()
                rc2, out2, err2 = git(["status", "--porcelain"])
            except Exception as e:
                log("index rebuild failed: %s" % e)
        if rc2 != 0:
            return None, "rc=%s %s %s" % (rc, err[-300:], out[-200:])
        out = out2
    files = [ln[3:].strip().strip('"') for ln in out.splitlines() if ln.strip()]
    return files, ""


def safety_check(files, bulk=False):
    limit = 2000 if bulk else MAX_FILES
    if len(files) > limit:
        return "too many files changed (%d > %d)%s" % (
            len(files), limit, "" if bulk else "; prefix subject with 'bulk:' to allow up to 2000")
    for f in files:
        low = f.lower()
        if low.endswith(BAD_SUFFIX) or low.startswith("secrets/") or "/.env" in low or low == ".env":
            return "blocked file in change set: %s" % f
    rc, out, _ = git(["rev-parse", "--abbrev-ref", "HEAD"])
    if rc != 0 or out.strip() != "main":
        return "branch is not main (%s)" % out.strip()
    return None


MUST = ('class="bnav"', "</html>", "<!-- ===== /DATA:SOURCES ===== -->", "<footer>")
S_OPEN, S_CLOSE = "<!-- ===== DATA:SOURCES ===== -->", "<!-- ===== /DATA:SOURCES ===== -->"


def guard_index():
    """推送前檢查 index.html 版型是否完整（排程改來源區時曾把頁尾＋底部導覽列吃掉）。
    壞了就用上一版（HEAD）的版型尾巴補回來，只保留這次新寫的來源清單。"""
    import re
    p = os.path.join(HERE, "index.html")
    cur = open(p, encoding="utf-8").read()
    if all(m in cur for m in MUST) and cur.count('<ol class="srcs">') == 1:
        return
    rc, good, _ = git(["show", "HEAD:index.html"])
    if rc != 0 or not all(m in good for m in MUST) or S_OPEN not in cur:
        log("guard_index: index.html broken and cannot repair; restoring HEAD copy")
        git(["checkout", "--", "index.html"])
        return
    i = cur.index(S_OPEN)
    seg = cur[i:]
    gi, ge = good.index(S_OPEN), good.index(S_CLOSE) + len(S_CLOSE)
    block = good[gi:ge]
    if '<ol class="srcs">' in seg:
        s = seg.rindex('<ol class="srcs">')
        e = seg.find("</ol>", s)
        if e > 0:
            newol = seg[s:e + 5]
            block = re.sub(r'<ol class="srcs">.*?</ol>', lambda m: newol, block, count=1, flags=re.S)
    fixed = cur[:i] + block + good[ge:]
    with open(p, "w", encoding="utf-8") as f:
        f.write(fixed)
    log("guard_index: repaired index.html tail (footer/nav) from HEAD")


# 2026-11-27 加：主 repo 的 git 物件庫在磁碟上壞了一處（11/25 下午起 commit 一直報
# "unable to create temporary file: Invalid argument / Error building trees"），首頁更新全卡在本機。
# 遇到這類錯誤就從 GitHub 重抓一份乾淨的 .git 換上去：網站檔案完全不動，
# 壞的 .git 搬到 D:\APP\_wl_main_git_broken_時間 保留（不刪），6 小時最多做一次。
OBJ_ERR = ("unable to create temporary file", "error building trees", "unable to write",
           "loose object", "function not implemented", "insufficient permission for adding an object",
           "is corrupt", "bad object", "object file", "unable to read")
_HEAL = {"t": 0.0}
CORE_KEEP = ("core.autocrlf", "core.safecrlf", "core.eol", "core.quotepath", "core.filemode",
             "core.ignorecase", "core.longpaths", "core.symlinks", "core.precomposeunicode")


def heal_main_git():
    import shutil
    if time.time() - _HEAL["t"] < 6 * 3600:
        return False, "healed less than 6 hours ago, skip"
    _HEAL["t"] = time.time()
    parent = os.path.dirname(HERE)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    fresh = os.path.join(parent, "_wl_main_git_new_" + stamp)
    broken = os.path.join(parent, "_wl_main_git_broken_" + stamp)
    rc, url, _ = git(["remote", "get-url", "origin"])
    url = (url or "").strip() or "https://github.com/wowwow3100-ctrl/daily-report.git"
    rc, _, err = gitc(["clone", "--no-checkout", "--depth", "50", "--branch", "main", "--single-branch",
                       url, fresh], parent, timeout=900)
    if rc != 0:
        shutil.rmtree(fresh, ignore_errors=True)
        return False, "clone failed: %s" % err[-300:]
    keep = []
    rc, cfg, _ = gitc(["config", "-f", os.path.join(HERE, ".git", "config"), "--get-regexp", r"^core\."], parent)
    for ln in (cfg or "").splitlines():
        k, _, v = ln.partition(" ")
        if k.lower() in CORE_KEEP:
            keep.append((k, v))
    try:
        os.replace(os.path.join(HERE, ".git"), broken)
    except OSError as e:
        shutil.rmtree(fresh, ignore_errors=True)
        return False, "move old .git failed (folder open in another program?): %s" % e
    try:
        os.replace(os.path.join(fresh, ".git"), os.path.join(HERE, ".git"))
    except OSError as e:
        try:
            os.replace(broken, os.path.join(HERE, ".git"))
        except OSError:
            pass
        shutil.rmtree(fresh, ignore_errors=True)
        return False, "move new .git failed: %s" % e
    shutil.rmtree(fresh, ignore_errors=True)
    for k, v in keep:
        git(["config", k, v])
    rc, _, err = git(["reset", "-q"])
    log("main .git replaced with fresh clone; old one kept at %s" % broken)
    return rc == 0, err


def do_push():
    global _last_push_ts
    if time.time() - _last_push_ts < RATE_LIMIT_SEC:
        write_result({"status": "rejected", "error": "rate limited, wait 30s"})
        return
    try:
        with open(REQ, encoding="utf-8") as f:
            msg = f.read().strip() or "update news site"
    except Exception:
        msg = "update news site"
    try:
        os.remove(REQ)
    except OSError:
        pass

    clear_locks()
    files, err = changed_files()
    if files is None:
        write_result({"status": "error", "error": "git status failed: %s" % err})
        return
    if not files:
        # 2026-12-22：上次 commit 了但沒推上去的，這裡補推（以前會回 noop，要等下次有新檔才跟著上去）
        rcu, ahead, _ = git(["rev-list", "--count", "origin/main..HEAD"])
        if rcu == 0 and ahead.strip() not in ("", "0"):
            rcp, op, ep = git(["push", "origin", "main"])
            _last_push_ts = time.time()
            write_result({"status": "ok" if rcp == 0 else "error", "output": "pushed %s pending commit(s)" % ahead.strip(),
                          "error": "" if rcp == 0 else ep[-1500:]})
            log("push pending (%s commits) -> %s" % (ahead.strip(), "OK" if rcp == 0 else "FAILED"))
            return
        write_result({"status": "noop", "output": "nothing to commit"})
        return
    subject_line = (msg.splitlines()[0] if msg else "").strip()
    bulk = subject_line.lower().startswith("bulk:")
    reason = safety_check(files, bulk=bulk)
    if reason:
        write_result({"status": "rejected", "error": reason, "files": files[:30]})
        log("REJECTED: %s" % reason)
        return

    subject = msg.splitlines()[0][:120]
    body = "\n".join(msg.splitlines()[1:]).strip()
    try:
        guard_index()
    except Exception as e:
        log("guard_index error: %s" % e)
    rc1, o1, e1 = git(["add", "-A"])
    if rc1 != 0:
        log("git add rc=%s err=%r" % (rc1, e1.strip()[-300:]))
    cargs = GIT_AUTHOR + ["commit", "-m", subject] + (["-m", body] if body else [])
    rc2, o2, e2 = git(cargs)
    if rc2 != 0 and "index.lock" in (e1 + e2) and "exists" in (e1 + e2).lower():
        # 我們自己的 git 都跑完了還有鎖 = 上一個 git 中途掛掉留下的，清掉再試一次
        log("commit blocked by a leftover index.lock; clearing and retrying once")
        time.sleep(6)
        clear_locks(min_age=5)
        rc1, o1, e1 = git(["add", "-A"])
        if rc1 != 0:
            log("git add (retry) rc=%s err=%r" % (rc1, e1.strip()[-300:]))
        rc2, o2, e2 = git(cargs)
    if rc1 in (3221225478, -1073741818) and time.time() - _HEAL["t"] > 6 * 3600:
        # 0xC0000006：git 讀 _wl_main_repo 打包檔時磁碟讀不到（12/11~12/14 卡三天就是這個）。
        # 重抓一份乾淨的 _wl_main_repo（舊的改名留著）再試一次；6 小時最多一次。
        _HEAL["t"] = time.time()
        log("git add crashed with 0xC0000006 (disk read error); re-cloning repo and retrying")
        time.sleep(6)
        clear_locks(min_age=5)
        if repair_main_git():
            rc1, o1, e1 = git(["add", "-A"])
            if rc1 != 0:
                log("git add (after re-clone) rc=%s err=%r" % (rc1, e1.strip()[-300:]))
            rc2, o2, e2 = git(cargs)
    if (rc1 != 0 or rc2 != 0) and any(s in (e1 + e2).lower() for s in OBJ_ERR):
        log("commit failed on object store (%s); healing main .git" % (e1 + e2).strip()[-160:].replace("\n", " | "))
        hok, herr = heal_main_git()
        log("heal main .git -> %s %s" % ("ok" if hok else "FAILED", (herr or "")[-200:]))
        if hok:
            files, err = changed_files()
            reason = "git status failed after heal: %s" % err if files is None else safety_check(files, bulk=bulk)
            if reason:
                write_result({"status": "rejected", "error": reason, "files": (files or [])[:30]})
                log("REJECTED after heal: %s" % reason)
                return
            rc1, o1, e1 = git(["add", "-A"])
            rc2, o2, e2 = git(cargs)
    rc3, o3, e3 = git(["push", "origin", "main"])
    rc4, sha, _ = git(["rev-parse", "--short", "HEAD"])

    ok = (rc1 == 0 and rc2 == 0 and rc3 == 0)
    _last_push_ts = time.time()
    write_result({
        "status": "ok" if ok else "error",
        "commit_hash": sha.strip(),
        "files": files,
        "output": (o1 + o2 + o3)[-1500:],
        "error": "" if ok else (e1 + e2 + e3)[-1500:],
    })
    log("push %s (%d files) -> %s" % ("OK" if ok else "FAILED", len(files), sha.strip()))


# ---------------------------------------------------------------------------
# 資料幫浦（2026-10-06 加）：GitHub Actions 的排程常常被延後或跳過，
# 營收、資金流向會卡住。改由這台電腦定時自己抓（台灣網路直連證交所／觀測站），
# 寫進 data 分支並推上去；Actions 留著當備援。
#   營收：每月 1~14 日 08:00~23:00 每小時一次；其他日子 08/14/20 點各一次
#   資金流向：週一到週五 14、15、17、20 點（45 分後）各一次
# data 分支放在 repo 外面的資料夾（D:\APP\_wl_data_branch），不會混進 main。
# ---------------------------------------------------------------------------
import sys
NOWIN = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW：pythonw 底下跑 git 不要跳黑窗
# 2026-11-24 改：data 分支改用「獨立 clone」(D:\APP\_wl_data_clone)。舊的 _wl_data_branch 是主 repo 的 worktree，
# 跟主 repo 共用物件庫；11/22 深夜有一個物件檔和 market/latest.json 在磁碟上壞掉（讀取會回 Function not implemented），
# 之後融資、重大訊息、資金流向、營收全部抓不了。獨立 clone 不碰那個壞掉的物件庫，再壞也能自己重抓。
DATA_WT = os.path.join(os.path.dirname(HERE), "_wl_data_clone_f")
PUMP_STATUS = os.path.join(HERE, ".pump_status")
_pump_done = {}


def gitc(args, cwd, timeout=240):
    try:
        p = subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, creationflags=NOWIN)
        return p.returncode, (p.stdout or ""), (p.stderr or "")
    except Exception as e:
        return 1, "", "subprocess error: %s" % e


def clear_data_lock(min_age=300):
    """data clone 裡放超過 5 分鐘的 index.lock 是上次中斷留下的，清掉就好，不用整份重抓。"""
    p = os.path.join(DATA_WT, ".git", "index.lock")
    try:
        if time.time() - os.path.getmtime(p) >= min_age:
            os.remove(p)
            log("cleared stale data clone index.lock")
    except OSError:
        pass


def ensure_data_wt():
    """準備 data 分支的獨立 clone：已經有就 fetch＋reset；壞了就把舊資料夾改名保留、重新 clone（不刪任何東西）。"""
    if os.path.exists(os.path.join(DATA_WT, ".git")):
        clear_data_lock()
        gitc(["fetch", "origin", "data"], DATA_WT)
        rc, _, err = gitc(["reset", "--hard", "origin/data"], DATA_WT, timeout=SLOW_GIT)
        if rc == 0:
            return True, ""
        try:
            os.replace(DATA_WT, DATA_WT + "_broken_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
            log("data clone broken, renamed and re-cloning: %s" % err[-200:])
        except OSError as e:
            return False, "reset failed: %s / rename failed: %s" % (err[-300:], e)
    rc, url, _ = gitc(["remote", "get-url", "origin"], HERE)
    url = (url or "").strip() or "https://github.com/wowwow3100-ctrl/daily-report.git"
    rc, _, err = gitc(["clone", "--depth", "50", "--branch", "data", "--single-branch", url, DATA_WT],
                      os.path.dirname(HERE), timeout=600)
    if rc == 0:
        log("data clone created at %s" % DATA_WT)
    return rc == 0, err


def pump(kind):
    script = {"revenue": "fetch_revenue.py", "sectors": "fetch_sectors.py", "market": "fetch_market.py", "material": "fetch_material.py"}[kind]
    st = {"kind": kind, "ts": datetime.datetime.now().isoformat(timespec="seconds")}
    ok, err = ensure_data_wt()
    if not ok:
        st.update(status="error", error="worktree: " + err[-400:])
    else:
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        try:
            p = subprocess.run([sys.executable, os.path.join(HERE, "tools", script), os.path.join(DATA_WT, kind)],
                               cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=300, env=env, creationflags=NOWIN)
            st["fetch"] = (p.stdout or "")[-600:] + (p.stderr or "")[-400:]
        except Exception as e:
            st["fetch"] = "fetch error: %s" % e
        gitc(["add", "-A"], DATA_WT)
        rc, _, _ = gitc(["diff", "--cached", "--quiet"], DATA_WT)
        if rc == 0:
            st["status"] = "nochange"
        else:
            gitc(GIT_AUTHOR + ["commit", "-m", "%s %s (local pump)" % (kind, datetime.datetime.now().strftime("%Y-%m-%d_%H%M"))], DATA_WT)
            rc, _, e1 = gitc(["push", "origin", "HEAD:data"], DATA_WT)
            if rc != 0:
                gitc(["pull", "--rebase", "origin", "data"], DATA_WT)
                rc, _, e1 = gitc(["push", "origin", "HEAD:data"], DATA_WT)
            st["status"] = "pushed" if rc == 0 else "push_error"
            if rc != 0:
                st["error"] = e1[-400:]
    try:
        allst = {}
        if os.path.exists(PUMP_STATUS):
            with open(PUMP_STATUS, encoding="utf-8") as f:
                allst = json.load(f)
        allst[kind] = st
        with open(PUMP_STATUS, "w", encoding="utf-8") as f:
            json.dump(allst, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    log("pump %s -> %s" % (kind, st.get("status")))


# ---------------------------------------------------------------------------
# 旺來資料庫每日更新（2026-11-02 加）：盤後叫 D:\APP\wanglai-db\daily_breadth.py
# 更新資料庫並算「生命線失守比例」（研究版：20 日均量千張以上＋還原價）。
# 它要跑 5~10 分鐘，所以另開背景程序、不卡住推送；算完它會自己寫 .pump_now 叫 market 推上網站。
#   週一到週五 14:50 跑；當天的還沒算到就 16:20、19:20、22:20 再試
# ---------------------------------------------------------------------------
DB_DIR = os.path.join(os.path.dirname(HERE), "wanglai-db")
if not os.path.isdir(DB_DIR):  # 情報站搬到 F 槽後，旺來資料庫還在 D:\APP
    DB_DIR = r"D:\APP\wanglai-db"


def spawn_dbupdate(force=False):
    st = {"kind": "dbupdate", "ts": datetime.datetime.now().isoformat(timespec="seconds")}
    runner = os.path.join(DB_DIR, "daily_breadth.py")
    done = None
    try:
        with open(os.path.join(DB_DIR, "out", "breadth_1000.json"), encoding="utf-8") as f:
            done = json.load(f).get("date")
    except Exception:
        pass
    try:
        running = time.time() - os.path.getmtime(os.path.join(DB_DIR, ".update.lock")) < 3600
    except OSError:
        running = False
    if not os.path.exists(runner):
        st["status"] = "missing"
    elif running:
        st["status"] = "running"
    elif done == datetime.date.today().isoformat() and not force:
        st["status"] = "uptodate"
    else:
        try:
            subprocess.Popen([sys.executable, runner, "--notify", HERE], cwd=DB_DIR,
                             creationflags=(NOWIN | 0x00000008) if os.name == "nt" else 0, close_fds=True)
            st["status"] = "spawned"
        except Exception as e:
            st.update(status="error", error=str(e)[:300])
    st["fetch"] = "breadth_1000.json date=%s" % done
    try:
        allst = {}
        if os.path.exists(PUMP_STATUS):
            with open(PUMP_STATUS, encoding="utf-8") as f:
                allst = json.load(f)
        allst["dbupdate"] = st
        with open(PUMP_STATUS, "w", encoding="utf-8") as f:
            json.dump(allst, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    log("pump dbupdate -> %s" % st["status"])


def run_kind(kind, force=False):
    if kind == "dbupdate":
        spawn_dbupdate(force=force)
    else:
        pump(kind)


def market_state(now):
    """看 data 分支 market/latest.json：
    done    ＝今天的融資＋維持率都已經推上去了（晚上不用再抓）
    trading ＝今天有開盤（加權收盤是今天的），但融資還沒到 → 繼續每 10 分鐘看
    unknown ＝讀不到／判斷不出來"""
    try:
        with open(os.path.join(DATA_WT, "market", "latest.json"), encoding="utf-8") as f:
            j = json.load(f)
    except Exception:
        return "unknown"
    today = now.strftime("%Y-%m-%d")
    if j.get("date") == today and str((j.get("keep") or {}).get("date", "")) == now.strftime("%Y%m%d"):
        return "done"
    if (j.get("index") or {}).get("date") == today:
        return "trading"
    return "unknown"


_QUICK = {"t": 0.0, "last": None}


def twse_margin_ready(now):
    """輕量檢查（2026-11-09 加）：只打證交所 2 個小請求，看「今天」的融資、維持率公布了沒。
    回傳 (融資好了, 維持率好了)；連不上就當作還沒好（10 分鐘一次的完整抓取照樣會跑）。"""
    import urllib.request
    ds = now.strftime("%Y%m%d")
    ua = {"User-Agent": "Mozilla/5.0 (wanglai-news market)", "Accept": "application/json"}

    def get(url):
        with urllib.request.urlopen(urllib.request.Request(url, headers=ua), timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    m_ok = k_ok = False
    try:
        j = get("https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date=%s&selectType=MS&response=json" % ds)
        if str(j.get("date")) == ds:
            for t in (j.get("tables") or []):
                for r in (t.get("data") or []):
                    if r and len(r) > 5 and "融資金額" in str(r[0]) and str(r[5]).replace(",", "").strip() not in ("", "0"):
                        m_ok = True
    except Exception:
        pass
    try:
        j = get("https://www.twse.com.tw/rwd/zh/marginTrading/BFIJ4U_TREND?response=json&days=2&date=%s" % ds)
        rows = [x for x in (j.get("data") or []) if isinstance(x, dict)]
        k_ok = bool(rows) and str(rows[-1].get("date")) == ds
    except Exception:
        pass
    return m_ok, k_ok


def market_dates():
    """data 分支 market/latest.json 現在是哪一天的融資（YYYY-MM-DD）、哪一天的維持率（YYYYMMDD）。"""
    try:
        with open(os.path.join(DATA_WT, "market", "latest.json"), encoding="utf-8") as f:
            j = json.load(f)
        return j.get("date"), str((j.get("keep") or {}).get("date", ""))
    except Exception:
        return None, ""


def pump_due(now):
    due = []
    h, m, d, wd = now.hour, now.minute, now.day, now.weekday()
    if (1 <= d <= 14 and 8 <= h <= 23 and m >= 5) or (h in (8, 14, 20) and m >= 25):
        key = ("revenue", now.strftime("%Y%m%d%H"))
        if key not in _pump_done:
            due.append(key)
    if wd < 5 and h in (14, 15, 17, 20) and m >= 45:
        key = ("sectors", now.strftime("%Y%m%d%H"))
        if key not in _pump_done:
            due.append(key)
    # 重大訊息：每天 07~23 點每小時一次（證交所 OpenAPI 白天會陸續更新）
    if 7 <= h <= 23 and m >= 15:
        key = ("material", now.strftime("%Y%m%d%H"))
        if key not in _pump_done:
            due.append(key)
    # 融資／維持率／風險戶（2026-11-03 改，11-09 加 2 分鐘輕量檢查）：證交所多半 20:50～21:05 公布（11/03 21:04、11/09 20:59 已經有），
    # 以前 21:45 才第一次抓，會晚將近一小時。改成：平日 17:30 起每 10 分鐘看一次，抓到「今天」的就停。
    # 今天是不是交易日看 data 分支裡加權收盤的日期（14:40／15:40 那兩次會先抓到）；
    # 判斷不出來（例如加權那次也沒抓到）就退回舊的 21:45／22:45／23:45。隔天 07:10 補抓照舊。
    if wd < 5 and (h >= 18 or (h == 17 and m >= 30)):
        mst = market_state(now)
        if mst == "trading":
            key = ("market", now.strftime("%Y%m%d%H") + "_%d" % (m // 10))
            if key not in _pump_done:
                due.append(key)
            # 2026-11-09 加：每 2 分鐘輕量檢查一次證交所，一公布就馬上抓（11/09 20:5x 公布，10 分鐘一次會慢最多 10 分鐘）
            elif time.time() - _QUICK["t"] >= 110:
                _QUICK["t"] = time.time()
                m_ok, k_ok = twse_margin_ready(now)
                jd, kd = market_dates()
                _QUICK["last"] = (now.strftime("%H:%M"), m_ok, k_ok)
                if (m_ok and jd != now.strftime("%Y-%m-%d")) or (k_ok and kd != now.strftime("%Y%m%d")):
                    key = ("market", "q" + now.strftime("%Y%m%d%H%M"))
                    if key not in _pump_done:
                        due.append(key)
        elif mst == "unknown" and h in (21, 22, 23) and m >= 45:
            key = ("market", now.strftime("%Y%m%d%H"))
            if key not in _pump_done:
                due.append(key)
    if (wd < 6 and h == 7 and m >= 10) or (wd < 5 and h in (14, 15) and m >= 40):
        key = ("market", now.strftime("%Y%m%d%H"))
        if key not in _pump_done:
            due.append(key)
    # 旺來資料庫＋生命線失守比例：平日 14:50；當天還沒算到就 16:20、19:20、22:20 再試（算到了會自動略過）
    if wd < 5 and ((h == 14 and m >= 50) or (h in (16, 19, 22) and m >= 20)):
        key = ("dbupdate", now.strftime("%Y%m%d%H"))
        if key not in _pump_done:
            due.append(key)
    return due


def run_pumps():
    if os.path.exists(os.path.join(HERE, ".pump_paused")):
        return
    for key in pump_due(datetime.datetime.now()):
        _pump_done[key] = 1
        try:
            run_kind(key[0])
        except Exception as e:
            log("pump %s crashed: %s" % (key[0], e))
    if os.path.exists(os.path.join(HERE, ".pump_now")):  # 手動立刻跑一次（內容寫 revenue 或 sectors，空白＝兩個都跑）
        try:
            with open(os.path.join(HERE, ".pump_now"), encoding="utf-8") as f:
                want = f.read().strip()
            os.remove(os.path.join(HERE, ".pump_now"))
        except Exception:
            want = ""
        # 可以一次寫好幾種（空白隔開）；dbupdate＝立刻更新旺來資料庫＋失守比例
        for k in (["revenue", "sectors", "market", "material"] if not want else want.split()):
            try:
                run_kind(k, force=True)
            except Exception as e:
                log("pump %s crashed: %s" % (k, e))


_SELF_MTIME = os.path.getmtime(os.path.abspath(__file__))


def maybe_reload():
    """push_daemon.py 被更新了就自己重開（不用再請使用者手動重啟）。"""
    try:
        if os.path.getmtime(os.path.abspath(__file__)) != _SELF_MTIME:
            log("source changed, reloading")
            subprocess.Popen([sys.executable, os.path.abspath(__file__), "--reloaded"], cwd=HERE,
                             creationflags=(NOWIN | 0x00000008) if os.name == "nt" else 0, close_fds=True)
            os._exit(0)
    except Exception as e:
        log("reload failed: %s" % e)


def another_running():
    """已經有一隻守護在跑（心跳 20 秒內有更新）就不要再開第二隻，避免重複推送。"""
    try:
        age = time.time() - os.path.getmtime(HEARTBEAT)
        with open(HEARTBEAT, encoding="utf-8") as f:
            pid = f.read().strip().split("PID=")[-1]
        return age < 20 and pid and int(pid) != os.getpid()
    except Exception:
        return False


_LOCK = None


def take_lock(wait=45):
    """只准一隻守護在跑：綁 127.0.0.1:47831 當鎖（程式結束 Windows 會自動放掉）。"""
    global _LOCK
    import socket
    end = time.time() + wait
    while True:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if os.name == "nt":
                s.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", -5), 1)
            s.bind(("127.0.0.1", 47831))
            s.listen(1)
            _LOCK = s
            return True
        except OSError:
            s.close()
            if time.time() > end:
                return False
            time.sleep(3)


def beat_forever():
    """心跳獨立一條線：抓資料卡很久也照樣報平安，看門狗就不會一直多開。"""
    while True:
        try:
            with open(HEARTBEAT, "w", encoding="utf-8") as f:
                f.write("%s PID=%d\n" % (datetime.datetime.now().isoformat(timespec="seconds"), os.getpid()))
        except Exception:
            pass
        time.sleep(15)


def main():
    if os.path.exists(os.path.join(HERE, ".push_stop")):
        return
    if not take_lock(45 if "--reloaded" in sys.argv else 5):
        return
    import threading
    threading.Thread(target=beat_forever, daemon=True).start()
    log("news push daemon started PID=%d (lock ok)" % os.getpid())
    try:  # 看門狗排程一律指向這個資料夾的 watchdog.py（搬家後自動修正）
        exe = sys.executable
        if exe.lower().endswith("python.exe") and os.path.exists(exe[:-10] + "pythonw.exe"):
            exe = exe[:-10] + "pythonw.exe"
        r = subprocess.run(["schtasks", "/change", "/tn", "WanglaiPushWatchdog", "/tr",
                            '"%s" "%s"' % (exe, os.path.join(HERE, "watchdog.py"))],
                           capture_output=True, text=True, creationflags=NOWIN if os.name == "nt" else 0, timeout=60)
        log("watchdog task -> %s rc=%s %s" % (HERE, r.returncode, (r.stderr or r.stdout or "").strip()[:120]))
    except Exception as e:
        log("watchdog task update failed: %s" % e)
    while True:
        try:
            if os.path.exists(os.path.join(HERE, ".push_stop")):  # 搬家用：這份停掉、不再重開
                log("stop requested (.push_stop), exiting")
                os._exit(0)
            if os.path.exists(os.path.join(HERE, ".push_restart")):
                os.remove(os.path.join(HERE, ".push_restart"))
                log("restart requested")
                subprocess.Popen([sys.executable, os.path.abspath(__file__), "--reloaded"], cwd=HERE,
                                 creationflags=(NOWIN | 0x00000008) if os.name == "nt" else 0, close_fds=True)
                os._exit(0)
            maybe_reload()
            if os.path.exists(PAUSE):
                time.sleep(POLL_SEC)
                continue
            if os.path.exists(REQ):
                do_push()
            run_pumps()
        except Exception as e:
            log("loop error: %s" % e)
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    main()
