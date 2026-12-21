"""Pembuat Laporan (FR-09): ringkasan per lot dalam CSV atau PDF."""
import csv
import io
from datetime import datetime

from services.vision.model import CLASS_NAMES

STATUS_LABEL = {"DITERIMA": "Diterima", "RAGU": "Ragu", "PERLU_FOTO_ULANG": "Belum selesai",
                "MENUNGGU_FOTO": "Belum selesai"}


def summarize(scans: list[dict]) -> dict:
    counts = {c: 0 for c in CLASS_NAMES}
    ragu = belum = 0
    for s in scans:
        if s["status"] == "DITERIMA":
            counts[CLASS_NAMES[s["kelas_akhir"]]] += 1
        elif s["status"] == "RAGU":
            ragu += 1
        else:
            belum += 1
    return {"per_kelas": counts, "ragu": ragu, "belum_selesai": belum, "total": len(scans)}


def _kelas(s):
    if s["status"] == "DITERIMA":
        return CLASS_NAMES[s["kelas_akhir"]]
    if s["status"] == "RAGU":
        return f"Ragu ({CLASS_NAMES[s['kelas_teratas']]} / {CLASS_NAMES[s['kelas_kedua']]})"
    return "-"


def to_csv(lot: dict, scans: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    sm = summarize(scans)
    w.writerow(["Laporan Lot SIMANGGA"]); w.writerow(["Lot", lot["nama"]]); w.writerow(["Lokasi", lot.get("lokasi") or "-"])
    w.writerow(["Dibuat", datetime.now().strftime("%Y-%m-%d %H:%M")])
    w.writerow(["Versi model", ", ".join(sorted({s["versi_model"] for s in scans if s["versi_model"]})) or "-"])
    w.writerow([])
    w.writerow(["Ringkasan"])
    for k, v in sm["per_kelas"].items():
        w.writerow([k, v])
    w.writerow(["Ragu", sm["ragu"]]); w.writerow(["Belum selesai", sm["belum_selesai"]]); w.writerow(["Total", sm["total"]])
    w.writerow([])
    w.writerow(["scan_id", "waktu", "status", "kelas", "keyakinan", "margin", "jumlah_foto", "versi_model"])
    for s in scans:
        w.writerow([s["scan_id"], s["waktu"], STATUS_LABEL.get(s["status"], s["status"]), _kelas(s),
                    f"{s['p_maks']:.3f}" if s["p_maks"] is not None else "", f"{s['margin']:.3f}" if s["margin"] is not None else "",
                    s["jumlah_foto"], s["versi_model"] or ""])
    return buf.getvalue().encode("utf-8-sig")


def to_pdf(lot: dict, scans: list[dict], owner: str) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

    green = colors.HexColor("#1f5c3a"); light = colors.HexColor("#eef5ef"); amber = colors.HexColor("#f2b33d")
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm, bottomMargin=1.8 * cm,
                            title=f"Laporan Lot {lot['nama']}", author="SIMANGGA")
    ss = getSampleStyleSheet()
    h = ParagraphStyle("h", parent=ss["Title"], textColor=green, fontSize=20, alignment=0, spaceAfter=4)
    sub = ParagraphStyle("s", parent=ss["Normal"], textColor=colors.HexColor("#5b6b60"), fontSize=10)
    body = ParagraphStyle("b", parent=ss["Normal"], fontSize=10, leading=14)
    sm = summarize(scans)
    versi = ", ".join(sorted({s["versi_model"] for s in scans if s["versi_model"]})) or "-"
    el = [Paragraph("Laporan Lot SIMANGGA", h),
          Paragraph("Sistem Cerdas Pendeteksi Kematangan Buah Mangga", sub), Spacer(1, 10)]
    meta = [["Nama lot", lot["nama"]], ["Lokasi", lot.get("lokasi") or "-"], ["Pemilik", owner],
            ["Tanggal lot", lot["tanggal"][:10]], ["Dibuat", datetime.now().strftime("%d-%m-%Y %H:%M")],
            ["Versi model", versi]]
    t = Table(meta, colWidths=[4 * cm, 12 * cm])
    t.setStyle(TableStyle([("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 10),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    el += [t, Spacer(1, 14), Paragraph("<b>Ringkasan per tingkat kematangan</b>", body), Spacer(1, 6)]
    rows = [["Tingkat", "Jumlah buah", "Persentase"]]
    for k, v in list(sm["per_kelas"].items()) + [("Ragu", sm["ragu"]), ("Belum selesai", sm["belum_selesai"])]:
        rows.append([k, v, f"{(v / sm['total'] * 100) if sm['total'] else 0:.1f}%"])
    rows.append(["Total", sm["total"], "100%" if sm["total"] else "0%"])
    t = Table(rows, colWidths=[7 * cm, 4 * cm, 4 * cm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), green), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                           ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, light]),
                           ("BACKGROUND", (0, 6), (-1, 6), colors.HexColor("#fff4dc")),
                           ("LINEABOVE", (0, -1), (-1, -1), 0.8, green), ("ALIGN", (1, 0), (-1, -1), "CENTER"),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 5)]))
    el += [t, Spacer(1, 16), Paragraph("<b>Rincian pemindaian</b>", body), Spacer(1, 6)]
    rows = [["ID", "Waktu", "Status", "Hasil", "Keyakinan", "Foto"]]
    for s in scans:
        rows.append([s["scan_id"], s["waktu"].replace("T", " ")[:16], STATUS_LABEL.get(s["status"], s["status"]),
                     Paragraph(_kelas(s), ParagraphStyle("c", fontSize=8.5, leading=10)),
                     f"{s['p_maks'] * 100:.0f}%" if s["p_maks"] is not None else "-", s["jumlah_foto"]])
    t = Table(rows, colWidths=[1.3 * cm, 3.3 * cm, 2.6 * cm, 5.2 * cm, 2.2 * cm, 1.4 * cm], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), green), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                           ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, light]), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    el += [t, Spacer(1, 14), Paragraph(
        "<font color='#7a6a3a'>Catatan: saran dan klasifikasi hanya berdasarkan penampilan kulit buah. "
        "SIMANGGA tidak menjamin rasa, kualitas, maupun keamanan konsumsi. Hasil berstatus Ragu perlu dinilai manual.</font>",
        ParagraphStyle("n", fontSize=8.5, leading=11))]
    doc.build(el)
    return buf.getvalue()
