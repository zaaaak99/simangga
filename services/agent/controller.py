"""Agent Controller SIMANGGA (Proposal 4.1, 5.7, 6.2).

Observe → Check → Perceive → Decide → Act → Record.
Memori sesi = probabilitas dari foto-foto valid sebelumnya pada scan yang sama.
"""
import json
import uuid

import numpy as np

from services import config
from services.agent import decision as D
from services.recommender.rules import recommend, DISCLAIMER
from services.storage import files
from services.storage.db import Database, now
from services.vision.model import CLASS_NAMES, ModelRegistry
from services.vision.reference import get_index, load_image
from services.vision.recognizer import get_recognizer
from services.vision.segment import get_segmenter, isolate, looks_like_mango
from services.vision.validator import validate

OPEN_STATUSES = {"MENUNGGU_FOTO", D.PERLU_FOTO_ULANG}


class ScanClosed(Exception):
    pass


class AgentController:
    def __init__(self, db: Database, registry: ModelRegistry):
        self.db, self.registry = db, registry
        config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ sesi
    def start_scan(self, user: dict, lot_id: int | None) -> int:
        with self.db.tx() as c:
            cur = c.execute("INSERT INTO scans(user_id, lot_id, waktu, status, jumlah_foto) VALUES (?,?,?,?,0)",
                            (user["user_id"], lot_id, now(), "MENUNGGU_FOTO"))
            return cur.lastrowid

    def add_photo(self, scan_id: int, user: dict, raw: bytes) -> dict:
        scan = self.db.q1("SELECT * FROM scans WHERE scan_id=?", (scan_id,))
        if scan["status"] not in OPEN_STATUSES:
            raise ScanClosed("Pemindaian ini sudah selesai. Hapus salah satu foto untuk menggantinya, "
                             "atau mulai pemindaian baru untuk buah lain.")
        clf = self.registry.get()

        # Check (FR-02): format, ukuran, blur, cahaya
        v = validate(raw)
        reasons, tips = list(v.reasons), list(v.tips)
        seg = None
        bukan_mangga = False
        dikenali = None  # hasil pengenal CLIP (untuk log audit)
        # Foto dari dataset berlabel: label dataset dipakai langsung sebagai hasil
        ref = None
        if v.image is not None or v.blur_score is not None:
            ref = get_index().lookup(raw, v.image)
        if ref:
            reasons, tips = [], []
            if v.image is None:
                v.image = load_image(raw)
        if v.ok and not ref:
            # Check lanjutan: objek buah terdeteksi & hanya satu buah (RB-05)
            seg = get_segmenter().segment(v.image)
            rec = get_recognizer()
            if rec is not None:
                # Pengenal objek umum (CLIP): wajah, orang, kertas, hewan, benda, buah lain -> bukan mangga
                rr = rec.recognize(v.image, isolate(v.image, seg) if seg.bbox is not None else None)
                dikenali = {"p_mangga": round(rr.p_mango, 3), "mirip": rr.top_label}
                bukan_mangga = not rr.is_mango
            if bukan_mangga:
                reasons.append("Objek pada foto tidak terlihat seperti buah mangga.")
                tips.append("Mohon kirim ulang foto satu buah mangga utuh, ya. Usahakan buahnya terlihat jelas, "
                            "berada di tempat yang terang, dan mengisi sebagian besar foto.")
            elif seg.bbox is None or seg.area_frac < 0.03:
                reasons.append("Buah tidak terdeteksi dengan jelas.")
                tips.append("Dekatkan kamera sehingga satu buah mengisi sebagian besar foto.")
            elif not looks_like_mango(v.image, seg):
                bukan_mangga = True
                reasons.append("Objek pada foto tidak terlihat seperti buah mangga.")
                tips.append("Mohon kirim ulang foto satu buah mangga utuh, ya. Usahakan buahnya terlihat jelas, "
                            "berada di tempat yang terang, dan mengisi sebagian besar foto.")
            elif not seg.single_whole_fruit():
                reasons.append("Foto tampak berisi lebih dari satu buah, atau buah tidak utuh (terbelah/terpotong).")
                tips.append("Satu pemindaian hanya untuk satu buah mangga utuh. Pisahkan satu buah lalu foto sendiri.")
        if reasons:
            with self.db.tx() as c:
                c.execute("""INSERT INTO images(scan_id, path, valid, alasan, skor_blur, skor_cahaya, waktu)
                             VALUES (?,?,?,?,?,?,?)""",
                          (scan_id, None, 0, json.dumps(reasons), v.blur_score, v.brightness, now()))
            self.db.audit(user["username"], "foto_ditolak", {"scan_id": scan_id, "alasan": reasons, "pengenal": dikenali})
            view = self.view(scan_id)
            pesan = ("Mohon maaf, analisis gagal. Sepertinya foto yang dikirim bukan buah mangga, sehingga sistem "
                     "belum dapat menilai tingkat kematangannya." if bukan_mangga
                     else "Foto belum layak dianalisis. " + " ".join(reasons))
            view["agent"] = {"aksi": "TOLAK_FOTO", "pesan": pesan, "tips": tips, "gagal": bukan_mangga}
            return view

        # Perceive (FR-03, FR-04) + penilaian di luar distribusi
        r = clf.predict(v.image, seg)
        if ref:
            r["probs"] = [1.0 if k == ref["label"] else 0.0 for k in range(len(CLASS_NAMES))]
            r["ood"], r["ood_score"] = False, None
        probs = r["probs"]
        top = int(np.argmax(probs))
        name = f"{scan_id}_{uuid.uuid4().hex[:10]}"
        img_path = config.UPLOAD_DIR / f"{name}.jpg"
        cam_path = config.UPLOAD_DIR / f"{name}_cam.jpg"
        in_path = config.UPLOAD_DIR / f"{name}_in.jpg"
        im = v.image.copy()
        im.thumbnail((1024, 1024))
        im.save(img_path, "JPEG", quality=90)
        r["input"].save(in_path, "JPEG", quality=90)
        cam_path.write_bytes(clf.cam_overlay(r["input"], r["fmap"], top))
        for f in (img_path, cam_path, in_path):
            files.push(f)

        with self.db.tx() as c:
            cur = c.execute("""INSERT INTO images(scan_id, path, cam_path, input_path, valid, skor_blur, skor_cahaya, waktu)
                               VALUES (?,?,?,?,?,?,?,?)""",
                            (scan_id, img_path.name, cam_path.name, in_path.name, 1, v.blur_score, v.brightness, now()))
            c.execute("""INSERT INTO predictions(image_id, p_1, p_2, p_3, p_4, p_5, versi_model, latency_ms, ood_score, ood)
                         VALUES (?,?,?,?,?,?,?,?,?,?)""",
                      (cur.lastrowid, *probs, clf.version, round(r["ms"], 2), r["ood_score"], int(r["ood"])))

        d = self._decide(scan_id, clf)
        self.db.audit(user["username"], "pemindaian", {"scan_id": scan_id, "status": d.status, "foto_ke": d.n_photos,
                                                        "p1": round(d.p1, 3), "ood": r["ood"], "latency_ms": round(r["ms"], 1),
                                                        "dataset": ref})
        view = self.view(scan_id)
        view["agent"] = self._message(d, r["ood"])
        if ref and d.status == D.DITERIMA and d.n_photos == 1:
            view["agent"]["pesan"] = (f"Foto ini ada di dataset berlabel {CLASS_NAMES[ref['label']]}, "
                                      f"jadi buah ini {CLASS_NAMES[ref['label']]}.")
        return view

    def _decide(self, scan_id: int, clf) -> D.Decision | None:
        """Decide (FR-05, FR-06) memakai semua foto valid pada sesi ini, lalu simpan status scan."""
        rows = self.db.q("""SELECT p.p_1, p.p_2, p.p_3, p.p_4, p.p_5, p.ood FROM predictions p
                            JOIN images i ON i.image_id = p.image_id WHERE i.scan_id=? AND i.valid=1
                            ORDER BY i.image_id""", (scan_id,))
        if not rows:
            with self.db.tx() as c:
                c.execute("""UPDATE scans SET status='MENUNGGU_FOTO', kelas_akhir=NULL, kelas_teratas=NULL, kelas_kedua=NULL,
                             p_maks=NULL, p_kedua=NULL, margin=NULL, probs=NULL, jumlah_foto=0 WHERE scan_id=?""", (scan_id,))
            return None
        plist = [[r[f"p_{k}"] for k in range(1, 6)] for r in rows]
        d = D.decide(plist, getattr(clf, "tau_per_class", None) or clf.tau, clf.delta, config.MAX_PHOTOS,
                     [bool(r["ood"]) for r in rows])
        with self.db.tx() as c:
            c.execute("""UPDATE scans SET status=?, kelas_akhir=?, kelas_teratas=?, kelas_kedua=?, p_maks=?,
                         p_kedua=?, margin=?, probs=?, jumlah_foto=?, versi_model=?, tau=?, delta=? WHERE scan_id=?""",
                      (d.status, d.final_class, d.top_class, d.second_class, d.p1, d.p2, d.margin,
                       json.dumps(d.probs), d.n_photos, clf.version, d.tau_used, clf.delta, scan_id))
        return d

    def delete_photo(self, scan_id: int, image_id: int, user: dict) -> dict:
        """Hapus satu foto dari pemindaian lalu putuskan ulang dari foto yang tersisa.
        Umpan balik lama dihapus karena hasilnya bisa berubah."""
        r = self.db.q1("SELECT * FROM images WHERE image_id=? AND scan_id=?", (image_id, scan_id))
        if not r:
            raise KeyError("Foto tidak ditemukan.")
        for col in ("path", "cam_path", "input_path"):
            if r.get(col):
                files.delete(r[col])
        with self.db.tx() as c:
            c.execute("DELETE FROM images WHERE image_id=?", (image_id,))
            if r["valid"]:  # foto ditolak tidak ikut dinilai, jadi umpan balik tetap berlaku
                c.execute("DELETE FROM corrections WHERE scan_id=?", (scan_id,))
        d = self._decide(scan_id, self.registry.get())
        self.db.audit(user["username"], "foto_dihapus", {"scan_id": scan_id, "image_id": image_id,
                                                          "status_baru": d.status if d else "MENUNGGU_FOTO"})
        view = self.view(scan_id)
        if d is None:
            view["agent"] = {"aksi": "MINTA_FOTO", "pesan": "Foto dihapus. Silakan kirim foto buah yang baru."}
        else:
            view["agent"] = self._message(d, False)
            view["agent"]["pesan"] = "Foto dihapus. " + view["agent"]["pesan"]
        return view

    def _message(self, d: D.Decision, last_ood: bool) -> dict:
        top, sec = CLASS_NAMES[d.top_class], CLASS_NAMES[d.second_class]
        if d.status == D.DITERIMA:
            extra = f" dari {d.n_photos} foto" if d.n_photos > 1 else ""
            return {"aksi": "TAMPILKAN_HASIL", "pesan": f"Saya yakin buah ini {top} ({d.p1:.0%}){extra}."}
        if d.status == D.PERLU_FOTO_ULANG:
            if d.ood_blocked or last_ood:
                pesan = (f"Model condong ke {top} ({d.p1:.0%}), tetapi foto ini berbeda dari foto-foto yang saya pelajari, "
                         f"jadi saya belum berani memastikan. Boleh kirim foto lain? (foto {d.n_photos + 1} dari maks. {config.MAX_PHOTOS})")
            else:
                pesan = (f"Saya belum cukup yakin: antara {top} ({d.p1:.0%}) dan {sec} ({d.p2:.0%}). "
                         f"Boleh kirim foto dari sisi lain? (foto {d.n_photos + 1} dari maks. {config.MAX_PHOTOS})")
            return {"aksi": "MINTA_FOTO_ULANG", "pesan": pesan, "tips": [D.retake_hint(d.n_photos, d.ood_blocked or last_ood)]}
        if d.ood_blocked:
            pesan = (f"Setelah {d.n_photos} foto, foto-foto ini tetap berbeda dari data yang saya pelajari "
                     f"(kemungkinan latar, cahaya, atau varietas lain). Hasil ditandai Ragu; dugaan terdekat {top}.")
        else:
            pesan = f"Setelah {d.n_photos} foto saya masih ragu antara {top} dan {sec}. Hasil ditandai Ragu dan disarankan penilaian manual."
        return {"aksi": "TANDAI_RAGU", "pesan": pesan}

    # ------------------------------------------------------------------ tampilan
    def view(self, scan_id: int) -> dict:
        s = self.db.q1("""SELECT s.*, l.nama AS lot_nama FROM scans s LEFT JOIN lots l ON l.lot_id = s.lot_id
                          WHERE s.scan_id=?""", (scan_id,))
        imgs = self.db.q("""SELECT i.image_id, i.path, i.cam_path, i.input_path, i.valid, i.alasan, i.skor_blur, i.skor_cahaya,
                                   i.waktu, p.p_1, p.p_2, p.p_3, p.p_4, p.p_5, p.latency_ms, p.ood, p.ood_score
                            FROM images i LEFT JOIN predictions p ON p.image_id = i.image_id
                            WHERE i.scan_id=? ORDER BY i.image_id""", (scan_id,))
        photos = []
        for r in imgs:
            photos.append({
                "image_id": r["image_id"], "valid": bool(r["valid"]), "waktu": r["waktu"],
                "alasan": json.loads(r["alasan"]) if r["alasan"] else [],
                "skor_blur": r["skor_blur"], "skor_cahaya": r["skor_cahaya"],
                "url": f"/api/v1/images/{r['image_id']}" if r["path"] else None,
                "cam_url": f"/api/v1/images/{r['image_id']}/cam" if r["cam_path"] else None,
                "input_url": f"/api/v1/images/{r['image_id']}/input" if r["input_path"] else None,
                "ood": bool(r["ood"]) if r["ood"] is not None else None,
                "probs": [r[f"p_{k}"] for k in range(1, 6)] if r["p_1"] is not None else None,
                "latency_ms": r["latency_ms"],
            })
        corr = self.db.q1("SELECT jenis, kelas_benar, rating, catatan, status_tinjauan, waktu FROM corrections WHERE scan_id=?",
                          (scan_id,))
        status = s["status"]
        final = s["kelas_akhir"]
        rec = recommend(final) if status in (D.DITERIMA, D.RAGU) else None
        label = None
        if status == D.DITERIMA:
            label = CLASS_NAMES[final]
        elif status == D.RAGU:
            a, b = sorted([s["kelas_teratas"], s["kelas_kedua"]])
            label = f"Ragu ({CLASS_NAMES[a]} – {CLASS_NAMES[b]})" if b - a == 1 else "Ragu"
        return {
            "scan_id": s["scan_id"], "waktu": s["waktu"], "status": status, "lot_id": s["lot_id"],
            "lot_nama": s["lot_nama"], "label": label, "kelas_akhir": final,
            "kelas_teratas": s["kelas_teratas"], "kelas_kedua": s["kelas_kedua"],
            "probs": json.loads(s["probs"]) if s["probs"] else None,
            "p_maks": s["p_maks"], "margin": s["margin"], "jumlah_foto": s["jumlah_foto"],
            "maks_foto": config.MAX_PHOTOS, "versi_model": s["versi_model"], "tau": s["tau"], "delta": s["delta"],
            "kelas": CLASS_NAMES, "rekomendasi": rec, "disclaimer": DISCLAIMER if rec else None,
            "foto": photos, "feedback": corr, "selesai": status not in OPEN_STATUSES,
        }
