"""Programi gercek Instagram yerine sahte bir Instagram'la dener (internet gerekmez)."""
import datetime as dt, http.server, json, os, shutil, subprocess, sys, tempfile, threading, time, urllib.parse as up
TR = dt.timezone(dt.timedelta(hours=3))

class Sahte:
    def __init__(s, **k):
        s.kaplar, s.medya, s.yayin, s.istek, s.ayar, s.n = {}, [], [], [], k, 0
        s.kilit = threading.Lock()

def sunucu(S):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def don(self, kod, v):
            b = json.dumps(v).encode(); self.send_response(kod); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        def hata(self, kod, k, m, **e): self.don(kod, {"error": dict(message=m, code=k, **e)})
        def yetki(self):
            return self.headers.get("Authorization", "").split(" ")[-1] == S.ayar.get("anahtar", "gizli123")
        def do_GET(self):
            u = up.urlparse(self.path); y = u.path.strip("/").split("/")
            if y[0] == "dosya": self.send_response(200); b = b"V" * 5000; self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
            S.istek.append(("GET", self.path))
            if not self.yetki(): return self.hata(400, 190, "Invalid OAuth access token gizli-yanlis")
            if y[-1] == "media": return self.don(200, {"data": S.medya[::-1]})
            if y[0] == "777": return self.don(200, {"id": "777", "username": S.ayar.get("ad", "kimyamed")})
            if y[0] in S.kaplar:
                k = S.kaplar[y[0]]
                if k["kod"] == "IN_PROGRESS":
                    k["tur"] -= 1
                    if k["tur"] <= 0 and k["geldi"]: k["kod"] = "ERROR" if S.ayar.get("isleme_hatasi") else "FINISHED"
                return self.don(200, {"status_code": k["kod"], "status": "durum " + k["kod"]})
            for m in S.medya:
                if m["id"] == y[0]: return self.don(200, {"permalink": m["permalink"]})
            self.hata(400, 100, "yok")
        def do_POST(self):
            u = up.urlparse(self.path); y = u.path.strip("/").split("/"); ham = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            S.istek.append(("POST", self.path, ham[:3000] if y[0] != "yukle" else b"..."))
            if not self.yetki(): return self.hata(400, 190, "Invalid OAuth access token gizli-yanlis")
            if y[0] == "yukle":
                assert int(self.headers["file_size"]) == len(ham) == 5000 and self.headers["offset"] == "0" and self.headers["Authorization"].startswith("OAuth ")
                S.kaplar[y[1]]["geldi"] = True; return self.don(200, {"success": True})
            v = json.loads(ham)
            if y[-1] == "media":
                if S.ayar.get("izin_yok"): return self.hata(403, 10, "Application does not have permission")
                S.n += 1; i = f"K{S.n}"; S.kaplar[i] = dict(kod="IN_PROGRESS", tur=S.ayar.get("tur", 2), geldi="video_url" in v or "image_url" in v, v=v); return self.don(200, {"id": i, "uri": "x"})
            if y[-1] == "media_publish":
                k = S.kaplar[v["creation_id"]]
                if k["kod"] != "FINISHED": return self.hata(400, 9007, "not ready")
                k["kod"] = "PUBLISHED"; i = f"M{len(S.yayin) + 1}"; S.yayin.append((time.time(), k["v"]))
                S.medya.append(dict(id=i, caption=k["v"].get("caption", ""), permalink=f"https://www.instagram.com/reel/{i}/", timestamp="x"))
                if S.ayar.pop("cevap_kaybolsun", None): return self.hata(500, 2, "gecici", is_transient=True)
                return self.don(200, {"id": i})
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start(); return s

def video(n, sn, **k):
    return dict(dict(id=f"ders-{n}", hesap="kimyamed", tur="reel", zaman=(dt.datetime.now(TR) + dt.timedelta(seconds=sn)).isoformat(timespec="milliseconds"),
                video=f"{n}.mp4", kapak=f"{n}.jpg", ai=True, aciklama=f"Baslik {n}\n10. Sınıf Kimya · Ders {n} · Konu\n\nmetin"), **k)

def kos(S, s, kl, anahtar="gizli123", **env):
    a = f"http://127.0.0.1:{s.server_port}"
    e = dict(os.environ, VERI=kl, FB_ADRES=a, IG_ADRES=a + "/ig", YUKLE_ADRES=a + "/yukle", DOSYA_ADRESI=a + "/dosya/", YOKLA_SN="0", GIT_YOK="1", ANAHTAR_KIMYAMED=anahtar, **env)
    r = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "yayinla.py")], env=e, capture_output=True, text=True, timeout=90)
    assert "gizli" not in r.stdout + r.stderr, "ANAHTAR SIZDI: " + r.stdout + r.stderr
    assert "Traceback" not in r.stderr, r.stderr
    return r, json.load(open(kl + "/durum.json")) if os.path.exists(kl + "/durum.json") else {}

def ortam(videolar, **ayar):
    plan = {"hesaplar": {"kimyamed": {"kimlik": "777"}}, "videolar": videolar}
    plan.update(ayar.pop("plan", {})); S = Sahte(**ayar); kl = tempfile.mkdtemp(); json.dump(plan, open(kl + "/plan.json", "w")); return S, sunucu(S), kl

def t_normal():
    v = video(42, 3); S, s, kl = ortam([v, video(43, 7200)]); r, d = kos(S, s, kl)
    assert r.returncode == 0 and d["ders-42"]["durum"] == "yayinda" and d["ders-42"]["link"].endswith("/M1/") and "ders-43" not in d, (r.stdout, d)
    gec = S.yayin[0][0] - dt.datetime.fromisoformat(v["zaman"]).timestamp(); assert 0 <= gec < 2, gec
    g = S.yayin[0][1]; assert g["media_type"] == "REELS" and g["is_ai_generated"] is True and g["share_to_feed"] is True and g["cover_url"].endswith("42.jpg") and g["upload_type"] == "resumable" and "access_token" not in g, g
    r, d = kos(S, s, kl); assert len(S.yayin) == 1
    return f"{gec * 1000:.0f} ms sapma"
def t_zaten_var():
    S, s, kl = ortam([video(42, -5)]); S.medya.append(dict(id="E1", caption="Baslik 42 \n10. Sınıf Kimya · Ders 42 · Konu\nbaska metin", permalink="https://www.instagram.com/reel/E1/"))
    r, d = kos(S, s, kl); assert not S.yayin and not S.kaplar and d["ders-42"]["durum"] == "yayinda" and d["ders-42"]["link"].endswith("E1/"), (r.stdout, d)
def t_kayit_yarim():
    S, s, kl = ortam([video(42, -5)]); S.kaplar["K9"] = dict(kod="PUBLISHED", tur=0, geldi=True, v={}); S.medya.append(dict(id="M9", caption=video(42, 0)["aciklama"], permalink="https://www.instagram.com/reel/M9/"))
    json.dump({"ders-42": {"durum": "hazir", "kap": "K9"}}, open(kl + "/durum.json", "w")); r, d = kos(S, s, kl)
    assert not S.yayin and d["ders-42"]["durum"] == "yayinda" and d["ders-42"]["link"].endswith("M9/"), (r.stdout, d)
def t_cevap_kayboldu():
    S, s, kl = ortam([video(42, -5)], cevap_kaybolsun=True); r, d = kos(S, s, kl); assert len(S.yayin) == 1 and d["ders-42"]["durum"] == "yayinda" and d["ders-42"]["link"], (r.stdout, d)
def t_isleme_hatasi():
    S, s, kl = ortam([video(42, -5)], isleme_hatasi=True); kod = []
    for i in range(5): r, d = kos(S, s, kl); kod.append(r.returncode)
    assert not S.yayin and d["ders-42"]["durum"] == "hata" and d["ders-42"]["deneme"] == 4 and kod == [0, 0, 0, 1, 0], (kod, d)
def t_anahtar_bozuk():
    S, s, kl = ortam([video(42, -5), video(43, -4)]); r, d = kos(S, s, kl, anahtar="gizli-yanlis"); assert r.returncode == 1 and "kimyamed" in d["_hesap"] and d["ders-42"].get("durum") is None and not S.yayin, (r.stdout, d)
    r, d = kos(S, s, kl, anahtar="gizli-yanlis"); assert r.returncode == 0
    r, d = kos(S, s, kl); assert len(S.yayin) == 2 and not d["_hesap"], (r.stdout, d)
def t_izin_yok():
    S, s, kl = ortam([video(42, -5)], izin_yok=True); r, d = kos(S, s, kl); assert r.returncode == 1 and "permission" in d["_hesap"]["kimyamed"]["sorun"] and d["ders-42"].get("durum") is None, (r.stdout, d)
def t_baska_hesap():
    S, s, kl = ortam([video(42, -5)], ad="kimyamedstudyo"); r, d = kos(S, s, kl); assert r.returncode == 1 and not S.kaplar and "baska bir hesaba" in d["_hesap"]["kimyamed"]["sorun"], (r.stdout, d)
def t_gecikenler():
    S, s, kl = ortam([video(42, -3000), video(43, -2000), video(44, -1000)]); r, d = kos(S, s, kl); assert len(S.yayin) == 1 and "ders-43" not in d, (r.stdout, d)
    d["ders-42"]["yayin"] = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=21)).isoformat(); json.dump(d, open(kl + "/durum.json", "w")); r, d = kos(S, s, kl); assert len(S.yayin) == 2 and d["ders-43"]["durum"] == "yayinda" and "ders-44" not in d, (r.stdout, d)
def t_mola_ve_anahtarsiz():
    S, s, kl = ortam([video(42, -5)], plan={"mola": True}); r, d = kos(S, s, kl); assert not S.istek and r.returncode == 0
    S, s, kl = ortam([video(42, -5)]); r, d = kos(S, s, kl, anahtar=""); assert not S.istek and r.returncode == 0 and "calisan anahtar yok" in r.stdout
def t_kayit_gidemedi():
    S, s, kl = ortam([video(42, -5)]); subprocess.run("git init -q . && git config user.email a@b && git config user.name a && git add plan.json && git commit -qm x && git remote add origin /yok/boyle && git config push.default current", shell=True, cwd=kl, check=True)
    a = f"http://127.0.0.1:{s.server_port}"; e = dict(os.environ, VERI=kl, FB_ADRES=a, IG_ADRES=a, YUKLE_ADRES=a + "/yukle", DOSYA_ADRESI=a + "/dosya/", YOKLA_SN="0", ANAHTAR_KIMYAMED="gizli123", HIZLI="1")
    r = subprocess.run([sys.executable, "yayinla.py"], env=e, capture_output=True, text=True, timeout=200, cwd=os.path.dirname(os.path.abspath(__file__))); assert not S.yayin and "yazilamadi" in r.stdout, r.stdout + r.stderr
def t_hikaye_gonderi():
    h = video(1, -5, tur="hikaye", gorsel="h1.jpg"); h.pop("video"); h.pop("kapak"); g = video(2, 1, tur="gonderi", gorsel="g.jpg"); g.pop("video"); S, s, kl = ortam([h, g]); h_ = kos(S, s, kl)
    a, b = S.yayin[0][1], S.yayin[1][1]; assert a["media_type"] == "STORIES" and "caption" not in a and a["image_url"].endswith("h1.jpg") and "media_type" not in b and b["caption"], (a, b)

if __name__ == "__main__":
    bozuk = 0
    for ad, f in [(k, v) for k, v in list(globals().items()) if k.startswith("t_")]:
        t = time.time()
        try: n = f(); print(f"tamam  {ad[2:]:<18} {time.time() - t:4.1f} sn  {n or ''}")
        except AssertionError as e: bozuk += 1; print("BOZUK ", ad[2:], str(e)[:1500])
    print("hepsi tamam" if not bozuk else f"{bozuk} deneme bozuk"); sys.exit(bool(bozuk))
