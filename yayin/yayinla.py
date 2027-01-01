#!/usr/bin/env python3
"""Kimyamed Yayin: takvimdeki videolari zamani gelince Instagram'a yukler.

plan.json   : ne, ne zaman, hangi hesapta yayinlanacak (takvim)
durum.json  : her videonun son hali (program yazar)
Anahtarlar  : ortam degiskeni ANAHTAR_<HESAP> (GitHub'da gizli saklanir, hicbir yere yazdirilmaz)
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

KLASOR = os.environ.get("VERI", "veri")
DOSYA = os.environ.get("DOSYA_ADRESI", "https://raw.githubusercontent.com/medenigklp/kimyamed/yayin-dosyalar/")
FB = os.environ.get("FB_ADRES", "https://graph.facebook.com/v27.0")
IG = os.environ.get("IG_ADRES", "https://graph.instagram.com/v25.0")
YUKLE = os.environ.get("YUKLE_ADRES", "https://rupload.facebook.com/ig-api-upload/v27.0")
BAKIS = int(os.environ.get("BAKIS_DK", "25")) * 60      # bu kadar onceden hazirlamaya baslar
ARA = int(os.environ.get("ARA_DK", "20")) * 60          # geciken videolar arasinda en az bu kadar bosluk
YOKLA = int(os.environ.get("YOKLA_SN", "30"))           # Instagram islerken kac saniyede bir bakilir
SABIR = int(os.environ.get("SABIR_DK", "20")) * 60      # isleme en cok bu kadar beklenir
DENEME = 4                                              # bu kadar basarisizliktan sonra durur ve haber verir


class Hata(Exception):
    """kalici=True: yeniden denemek ise yaramaz. hesap=True: sorun videoda degil, izinde/anahtarda."""

    def __init__(self, mesaj, kalici=False, hesap=False):
        super().__init__(mesaj)
        self.kalici, self.hesap = kalici, hesap


def simdi():
    return dt.datetime.now(dt.timezone.utc)


def yaz(*a):
    print(simdi().astimezone(dt.timezone(dt.timedelta(hours=3))).strftime("%H:%M:%S"), *a, flush=True)


def temiz(metin, gizli):
    """Hata metninde anahtar gecerse siler."""
    for g in gizli:
        if g:
            metin = metin.replace(g, "***").replace(urllib.parse.quote(g, safe=""), "***")
    return re.sub(r"access_token=[^&\s\"']+", "access_token=***", metin)


class Hesap:
    def __init__(self, ad, anahtar, kimlik=None):
        self.ad, self.anahtar, self.kimlik = ad, anahtar, kimlik
        self.adres = None

    # --- ag ---
    def istek(self, yol, veri=None, adres=None, govde=None, basliklar=None, sure=60):
        url = (adres or self.adres) + yol
        b = {"Authorization": ("OAuth " if govde is not None else "Bearer ") + self.anahtar}
        b.update(basliklar or {})
        if govde is not None:
            d = govde
        elif veri is not None:
            d = json.dumps(veri).encode()
            b["Content-Type"] = "application/json"
        else:
            d = None
        r = urllib.request.Request(url, data=d, headers=b, method="POST" if d is not None else "GET")
        son = None
        for i in range(4):
            try:
                with urllib.request.urlopen(r, timeout=sure) as y:
                    return json.loads(y.read() or b"{}")
            except urllib.error.HTTPError as e:
                ham = e.read().decode("utf-8", "replace")
                try:
                    h = json.loads(ham).get("error", {})
                except ValueError:
                    h = {}
                mesaj = h.get("error_user_msg") or h.get("message") or ham[:300]
                kod = h.get("code")
                son = Hata(temiz(f"{e.code} / {kod} / {h.get('error_subcode')}: {mesaj}", [self.anahtar]),
                           kalici=kod == 100, hesap=kod in (190, 10, 200, 102))
                if e.code < 500 and not h.get("is_transient") and kod not in (1, 2, 4, 17):
                    raise son
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                son = Hata(temiz(f"ag: {e}", [self.anahtar]))
            # yayinlama istegi kendiliginden tekrarlanmaz: once kabin durumuna bakilir
            if yol.endswith("/media_publish"):
                raise son
            time.sleep(min(5 * 3 ** i, 60) if YOKLA else 0)
        raise son

    def baglan(self):
        """Anahtarin hangi kapidan calistigini ve hesabin numarasini bulur."""
        if self.adres:
            return
        ilk = None
        for adres in ([FB, IG] if not self.anahtar.startswith("IG") else [IG, FB]):
            try:
                if self.kimlik:
                    c = self.istek(f"/{self.kimlik}?fields=id,username", adres=adres)
                elif adres == IG:
                    c = self.istek("/me?fields=user_id,username", adres=adres)
                    c["id"] = c.get("user_id") or c.get("id")
                else:
                    raise Hata("hesap numarasi (kimlik) gerekli", hesap=True)
                if c.get("username", "").lower() != self.ad.lower():
                    raise Hata(f"anahtar baska bir hesaba ait: {c.get('username')}", hesap=True)
                self.adres, self.kimlik = adres, str(c["id"])
                return
            except Hata as e:
                ilk = ilk or e
        raise ilk

    # --- Instagram isleri ---
    def son_gonderiler(self, n=30):
        c = self.istek(f"/{self.kimlik}/media?fields=id,caption,permalink,timestamp&limit={n}")
        return c.get("data", [])

    def kap_ac(self, x):
        """Videoyu Instagram'a gonderir; henuz yayinlanmaz. Kabin numarasini dondurur."""
        tur = x.get("tur", "reel")
        v = {}
        if tur == "hikaye":
            v["media_type"] = "STORIES"
        else:
            v["caption"] = x.get("aciklama", "")
        if tur == "reel":
            v.update(media_type="REELS", share_to_feed=bool(x.get("akista", True)))
            if x.get("kapak"):
                v["cover_url"] = adres(x["kapak"])
            elif x.get("kapak_ms") is not None:
                v["thumb_offset"] = int(x["kapak_ms"])
        if x.get("ortak") and tur != "hikaye":
            v["collaborators"] = x["ortak"]
        if x.get("ai"):
            v["is_ai_generated"] = True
        if x.get("gorsel"):
            v["image_url"] = adres(x["gorsel"])
            return self.istek(f"/{self.kimlik}/media", v)["id"]
        if self.adres != FB or x.get("bagla"):
            v["video_url"] = adres(x["video"])
            return self.istek(f"/{self.kimlik}/media", v)["id"]
        v["upload_type"] = "resumable"
        kap = self.istek(f"/{self.kimlik}/media", v)["id"]
        ham = indir(adres(x["video"]))
        yaz("   video gonderiliyor", f"{len(ham) / 1e6:.1f} MB")
        c = self.istek(f"/{kap}", adres=YUKLE, govde=ham, sure=600,
                       basliklar={"offset": "0", "file_size": str(len(ham)), "Content-Type": "application/octet-stream"})
        if not c.get("success", True):
            raise Hata(f"video gitmedi: {str(c)[:200]}")
        return kap

    def kap_durumu(self, kap):
        c = self.istek(f"/{kap}?fields=status_code,status")
        return c.get("status_code"), c.get("status", "")

    def yayinla(self, kap):
        return self.istek(f"/{self.kimlik}/media_publish", {"creation_id": kap})["id"]

    def baglanti(self, medya):
        return self.istek(f"/{medya}?fields=permalink").get("permalink")


def adres(ad):
    return ad if ad.startswith("http") else DOSYA + urllib.parse.quote(ad)


def indir(url):
    son = None
    for i in range(4):
        try:
            with urllib.request.urlopen(url, timeout=300) as y:
                return y.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            son = e
            time.sleep(5 * (i + 1) if YOKLA else 0)
    raise Hata(f"dosya alinamadi: {url.rsplit('/', 1)[-1]}: {son}")


# --- kayit ---
def oku(ad, yoksa):
    try:
        with open(os.path.join(KLASOR, ad), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return yoksa


def kaydet(durum, not_):
    """durum.json'u yazar ve GitHub'a gonderir. Gonderemezse Hata verir."""
    with open(os.path.join(KLASOR, "durum.json"), "w", encoding="utf-8") as f:
        json.dump(durum, f, ensure_ascii=False, indent=1, sort_keys=True)
    if os.environ.get("GIT_YOK"):
        return
    g = ["git", "-C", KLASOR]
    subprocess.run(g + ["add", "durum.json"], check=True)
    if subprocess.run(g + ["diff", "--cached", "--quiet"]).returncode == 0:
        return
    subprocess.run(g + ["commit", "-qm", not_], check=True)
    for i in range(5):
        if subprocess.run(g + ["push", "-q"]).returncode == 0:
            return
        subprocess.run(g + ["pull", "-q", "--rebase"])
        time.sleep(0 if os.environ.get("HIZLI") else 3 * (i + 1))
    raise Hata("kayit GitHub'a yazilamadi")


def zaman(x):
    z = dt.datetime.fromisoformat(x["zaman"])
    if z.tzinfo is None:
        z = z.replace(tzinfo=dt.timezone(dt.timedelta(hours=3)))
    return z.astimezone(dt.timezone.utc)


def imza(metin):
    """Aciklamanin ilk iki satiri: ayni video iki kez yayinlanmasin diye karsilastirilir."""
    s = [p.strip() for p in (metin or "").strip().split("\n") if p.strip()]
    return " | ".join(s[:2])


def bekle(hedef):
    while True:
        k = (hedef - simdi()).total_seconds()
        if k <= 0:
            return
        time.sleep(min(k, 30))


def hazirla(h, x, d, durum):
    """Kabi acar, Instagram'in islemesini bekler. Hazir kabin numarasini dondurur."""
    if d.get("kap"):
        kod, ayr = h.kap_durumu(d["kap"])
        if kod == "PUBLISHED":
            return "YAYINDA"
        if kod in ("EXPIRED", "ERROR"):
            yaz("   eski kap gecersiz:", kod, ayr)
            d.pop("kap")
    if not d.get("kap"):
        for g in h.son_gonderiler():
            if x.get("aciklama") and imza(g.get("caption")) == imza(x["aciklama"]):
                d.update(medya=g["id"], link=g.get("permalink"), not_="hesapta zaten vardi")
                return "YAYINDA"
        d["kap"] = h.kap_ac(x)
        d["durum"] = "hazirlaniyor"
        kaydet(durum, f"{x['id']}: Instagram'a gonderildi")
    son = time.time() + SABIR
    while True:
        kod, ayr = h.kap_durumu(d["kap"])
        if kod == "FINISHED":
            return d["kap"]
        if kod == "PUBLISHED":
            return "YAYINDA"
        if kod in ("ERROR", "EXPIRED"):
            d.pop("kap")
            raise Hata(f"Instagram videoyu isleyemedi: {ayr or kod}")
        if time.time() > son:
            raise Hata("Instagram hala isliyor, sonraki turda bakilacak")
        time.sleep(YOKLA)


def bitir(h, x, d, durum, medya=None):
    if medya:
        d["medya"] = medya
        try:
            d["link"] = h.baglanti(medya)
        except Hata as e:
            yaz("   baglanti alinamadi:", e)
    if not d.get("link"):
        for g in h.son_gonderiler():
            if x.get("aciklama") and imza(g.get("caption")) == imza(x["aciklama"]):
                d.update(medya=g["id"], link=g.get("permalink"))
                break
    d.update(durum="yayinda", yayin=simdi().isoformat(timespec="seconds"))
    d.pop("hata", None)
    kaydet(durum, f"{x['id']}: yayinda")
    yaz("   YAYINDA", d.get("link", ""))


def isle(h, x, durum, yalniz_hazirla=False):
    d = durum.setdefault(x["id"], {})
    h.baglan()
    kap = hazirla(h, x, d, durum)
    if kap == "YAYINDA":
        return bitir(h, x, d, durum)
    d["durum"] = "hazir"
    kaydet(durum, f"{x['id']}: hazir, saatini bekliyor")
    if yalniz_hazirla:
        return
    bekle(zaman(x))
    try:
        medya = h.yayinla(kap)
    except Hata as e:
        # cevap kaybolmus olabilir: gercekten yayinlandi mi, once ona bakilir
        time.sleep(YOKLA)
        if h.kap_durumu(kap)[0] == "PUBLISHED":
            return bitir(h, x, d, durum)
        raise e
    bitir(h, x, d, durum, medya)


def main():
    plan = oku("plan.json", {"hesaplar": {}, "videolar": []})
    durum = oku("durum.json", {})
    if plan.get("mola"):
        yaz("mola verilmis, hicbir sey yapilmadi")
        return 0
    hesaplar = {}
    for ad, b in plan.get("hesaplar", {}).items():
        k = os.environ.get("ANAHTAR_" + re.sub(r"\W", "_", ad).upper(), "").strip()
        if k:
            hesaplar[ad] = Hesap(ad, k, b.get("kimlik"))
    bitti = ("yayinda", "iptal", "hata")
    sira = sorted((x for x in plan.get("videolar", [])
                   if durum.get(x["id"], {}).get("durum") not in bitti and zaman(x) <= simdi() + dt.timedelta(seconds=BAKIS)),
                  key=zaman)
    yaz(f"takvimde {len(plan.get('videolar', []))} video, simdi sirada {len(sira)}, anahtari olan hesap: {len(hesaplar)}")
    sorun = 0
    for x in sira:
        h = hesaplar.get(x["hesap"])
        if not h:
            yaz(x["id"], "bekliyor:", x["hesap"], "icin calisan anahtar yok")
            continue
        # geciken videolar pes pese yigilmasin
        onceki = max([dt.datetime.fromisoformat(durum[y["id"]]["yayin"]) for y in plan["videolar"]
                      if y["hesap"] == x["hesap"] and durum.get(y["id"], {}).get("yayin")], default=None)
        gecikme = (simdi() - zaman(x)).total_seconds()
        if onceki and gecikme > 300 and (simdi() - onceki).total_seconds() < ARA:
            yaz(x["id"], "gecikti; oncekiyle arasinda bosluk kalsin diye sonraki tura birakildi")
            break
        yaz(x["id"], "->", x["hesap"], x["zaman"])
        try:
            isle(h, x, durum)
            if x["hesap"] in durum.get("_hesap", {}):
                durum["_hesap"].pop(x["hesap"])
                kaydet(durum, f"{x['hesap']}: baglanti duzeldi")
        except Hata as e:
            yaz("   HATA:", e)
            d = durum.setdefault(x["id"], {})
            if d.get("durum") == "yayinda":
                pass
            elif e.hesap:
                eski = durum.setdefault("_hesap", {}).get(x["hesap"])
                durum["_hesap"][x["hesap"]] = {"sorun": str(e)[:400], "zaman": simdi().isoformat(timespec="seconds")}
                sorun = sorun or not eski
                hesaplar.pop(x["hesap"])
            else:
                d["deneme"] = d.get("deneme", 0) + 1
                d["hata"] = str(e)[:400]
                if e.kalici or d["deneme"] >= DENEME:
                    d["durum"] = "hata"
                    sorun = 1
            try:
                kaydet(durum, f"{x['id']}: sorun")
            except Hata as e2:
                yaz("   ", e2)
    return int(bool(sorun))


if __name__ == "__main__":
    sys.exit(main())
