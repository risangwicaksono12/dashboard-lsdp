import re
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(
    page_title="Dashboard Kelengkapan Dokumen Program LSDP",
    page_icon="♻️",
    layout="wide",
)

# =====================================================================
# MASUKKAN LINK GOOGLE DRIVE / GOOGLE SHEETS ANDA DI SINI:
# Contoh Google Sheets : "https://docs.google.com/spreadsheets/d/1AbCdEf.../edit?usp=sharing"
# Contoh File Excel    : "https://drive.google.com/file/d/1AbCdEf.../view?usp=sharing"
# =====================================================================
GDRIVE_LINK = "https://docs.google.com/spreadsheets/d/17XUYxJeck9bDh6mJyBwiTVMLzxepYA3Eft2wdUTy1iA/edit?usp=drive_link"


def build_export_url(link: str) -> str:
    """Mengubah link share Google Drive/Sheets menjadi URL unduhan/ekspor langsung."""
    link = (link or "").strip()
    if "export?format=xlsx" in link or "export?format=csv" in link or "uc?export=download" in link:
        return link

    match_id = re.search(r"/d/([a-zA-Z0-9-_]+)", link)
    if not match_id:
        match_id = re.search(r"[?&]id=([a-zA-Z0-9-_]+)", link)

    file_id = match_id.group(1) if match_id else link
    if "docs.google.com/spreadsheets" in link:
        return f"https://docs.google.com/spreadsheets/d/{file_id}/export?format=xlsx"
    return f"https://drive.google.com/uc?export=download&id={file_id}"


def clean_daerah(name):
    if pd.isna(name):
        return ""
    s = str(name).strip()
    s = re.sub(r"\s*\(2027-2030\)", "", s)
    s = re.sub(r"\*", "", s)
    s = re.sub(r"^Kab\.\s*", "Kabupaten ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def fmt_id(val, dec=0):
    """Format angka Indonesia: titik ribuan, koma desimal."""
    try:
        num = float(val)
    except (TypeError, ValueError):
        return str(val)
    if np.isnan(num):
        return "0"
    s = f"{num:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def dms_to_dd(coord_str):
    """Mengonversi koordinat DMS atau desimal menjadi (lat, lon) dalam wilayah Indonesia."""
    if pd.isna(coord_str):
        return None, None
    text = str(coord_str).strip()

    dms_matches = re.findall(
        r"(\d+)[°\s]+(\d+)['\s]+(\d+(?:\.\d+)?)[\"″]?\s*([NSEWnsew]|LU|LS|BT|BB)?",
        text,
    )
    if len(dms_matches) >= 2:
        vals = []
        for deg, minute, sec, hemi in dms_matches[:2]:
            dd = float(deg) + float(minute) / 60.0 + float(sec) / 3600.0
            h = (hemi or "").upper()
            if h in ["S", "LS", "W", "BB"]:
                dd = -dd
            vals.append((dd, h))
        lat, lon = vals[0][0], vals[1][0]
        h1, h2 = vals[0][1], vals[1][1]
        if abs(lat) > 20 and 85 <= abs(lon) <= 150:
            lat, lon = lon, lat
            h1, h2 = h2, h1
        if h1 not in ["N", "LU", "S", "LS"] and 0 < lat < 15:
            lat = -lat
        if h2 not in ["E", "BT", "W", "BB"] and lon < 0:
            lon = abs(lon)
        if -15 <= lat <= 10 and 90 <= lon <= 145:
            return lat, lon
        return None, None

    nums = re.findall(r"(-?\d+\.\d+)", text)
    if len(nums) >= 2:
        lat, lon = float(nums[0]), float(nums[1])
        upper = text.upper()
        if abs(lat) > 20 and 85 <= abs(lon) <= 150:
            lat, lon = lon, lat
        if ("S" in upper or "LS" in upper) and lat > 0:
            lat = -lat
        if ("W" in upper or "BB" in upper) and lon > 0:
            lon = -lon
        if -15 <= lat <= 10 and 90 <= lon <= 145:
            return lat, lon
    return None, None


def render_table(df):
    df_disp = df.copy()
    for col in df_disp.columns:
        if pd.api.types.is_numeric_dtype(df_disp[col]):
            df_disp[col] = df_disp[col].apply(
                lambda x: fmt_id(x, 0 if pd.notna(x) and float(x).is_integer() else 2)
            )
    st.markdown(df_disp.to_html(index=False, escape=False), unsafe_allow_html=True)


@st.cache_data(ttl=300)
def load_all_data(url: str):
    # 1. Ringkasan 15 dokumen wajib
    df_ring = pd.read_excel(url, sheet_name="RINGKASAN", skiprows=8, nrows=15)
    df_ring = df_ring.dropna(subset=["Dokumen"]).copy()
    for c in ["Sudah Mengumpulkan", "Draft (belum ttd)", "BELUM Mengumpulkan"]:
        df_ring[c] = pd.to_numeric(df_ring[c], errors="coerce").fillna(0)
    df_ring["Total_Cek"] = (
        df_ring["Sudah Mengumpulkan"]
        + df_ring["Draft (belum ttd)"]
        + df_ring["BELUM Mengumpulkan"]
    )
    df_ring["Pct_Sudah"] = np.where(
        df_ring["Total_Cek"] > 0,
        df_ring["Sudah Mengumpulkan"] / df_ring["Total_Cek"] * 100,
        0,
    )

    # 2. AWP
    df_awp = pd.read_excel(url, sheet_name="AWP")
    df_awp = df_awp.dropna(subset=["DAERAH"]).copy()
    df_awp["Daerah_Clean"] = df_awp["DAERAH"].apply(clean_daerah)
    for c in [
        "ALOKASI HIBAH 2027",
        "USULAN DAERAH ON GRANTING (K1)",
        "USULAN BELANJA KEMENDAGRI (K2)",
        "DUKUNGAN APBD (K3)",
        "TOTAL USULAN PER DAERAH (K1 + K2)",
    ]:
        df_awp[c] = pd.to_numeric(df_awp[c], errors="coerce").fillna(0)

    # 3. Koordinat TPST
    df_coord = pd.read_excel(url, sheet_name="Koordinat Usulan Lokasi TPST")
    df_coord = df_coord.dropna(subset=["Daerah"]).copy()
    df_coord["Daerah_Clean"] = df_coord["Daerah"].apply(clean_daerah)
    coords = df_coord["Titik Koordinat"].apply(dms_to_dd)
    df_coord["lat"] = [x[0] for x in coords]
    df_coord["lon"] = [x[1] for x in coords]

    # 4. Gabungan Teknis & Lahan
    df_gab = pd.read_excel(url, sheet_name="00_gabungan")
    df_gab = df_gab.dropna(subset=["Nama Kota/Kab"]).copy()
    df_gab["Daerah_Clean"] = df_gab["Nama Kota/Kab"].apply(clean_daerah)
    for c in [
        "Timbulan Sampah Eksisting (ton/hari)",
        "Timbulan Sampah ke TPA (ton/hari)",
    ]:
        df_gab[c] = pd.to_numeric(df_gab[c], errors="coerce").fillna(0)

    df_lahan = pd.read_excel(url, sheet_name="Lahan")
    df_lahan = df_lahan.dropna(subset=["Daerah"]).copy()
    df_lahan["Daerah_Clean"] = df_lahan["Daerah"].apply(clean_daerah)

    # 5. Armada Hulu Hilir (output PBG)
    df_arm_raw = pd.read_excel(url, sheet_name="Armada Hulu Hilir (output PBG)")
    df_arm_rows = []
    for _, row in df_arm_raw.iloc[4:].iterrows():
        daerah_val = clean_daerah(row.iloc[1])
        if not daerah_val or daerah_val.lower().startswith("total"):
            continue
        for idx in range(2, len(df_arm_raw.columns) - 3, 4):
            alat_name = str(df_arm_raw.iloc[2, idx]).strip()
            if not alat_name or alat_name.lower() == "nan":
                continue
            vals_4yr = [
                0.0 if pd.isna(pd.to_numeric(row.iloc[idx + k], errors="coerce"))
                else float(pd.to_numeric(row.iloc[idx + k], errors="coerce"))
                for k in range(4)
            ]
            if sum(vals_4yr) > 0:
                df_arm_rows.append({
                    "Daerah_Clean": daerah_val,
                    "Alat Angkut": alat_name,
                    "2027": vals_4yr[0],
                    "2028": vals_4yr[1],
                    "2029": vals_4yr[2],
                    "2030": vals_4yr[3],
                    "Total (2027-2030)": sum(vals_4yr),
                })
    df_armada = pd.DataFrame(df_arm_rows)

    return df_ring, df_awp, df_coord, df_gab, df_lahan, df_armada


# --- SIDEBAR ---
st.sidebar.title("⚙️ Pengaturan & Filter")
if st.sidebar.button("🔄 Refresh Data Sekarang"):
    st.cache_data.clear()
    st.rerun()

if not GDRIVE_LINK or "TEMPEL_LINK_GOOGLE_DRIVE_ANDA_DI_SINI" in GDRIVE_LINK:
    st.warning("Silakan isi variabel `GDRIVE_LINK` di baris atas `app.py` dengan link Google Drive/Sheets file V3 Anda.")
    st.stop()

export_url = build_export_url(GDRIVE_LINK)

try:
    df_ring, df_awp, df_coord, df_gab, df_lahan, df_armada = load_all_data(export_url)
except Exception as e:
    st.error(f"Gagal memuat data dari Google Drive. Pastikan link sudah diatur ke 'Anyone with the link'. Detail: {e}")
    st.stop()

daerah_list = ["Semua Daerah (30 Daerah)"] + sorted(df_awp["Daerah_Clean"].unique())
pilihan_daerah = st.sidebar.selectbox("Pilih Daerah:", daerah_list)

is_filtered = pilihan_daerah != "Semua Daerah (30 Daerah)"
awp_sub = df_awp[df_awp["Daerah_Clean"] == pilihan_daerah] if is_filtered else df_awp
coord_sub = df_coord[df_coord["Daerah_Clean"] == pilihan_daerah] if is_filtered else df_coord
gab_sub = df_gab[df_gab["Daerah_Clean"] == pilihan_daerah] if is_filtered else df_gab
lahan_sub = df_lahan[df_lahan["Daerah_Clean"] == pilihan_daerah] if is_filtered else df_lahan
arm_sub = (
    df_armada[df_armada["Daerah_Clean"] == pilihan_daerah]
    if not df_armada.empty and is_filtered
    else df_armada
)

# --- HEADER & KPI ---
st.title("📊 Dashboard Kelengkapan Dokumen Program LSDP")
st.caption(f"Mode Tampilan: **{pilihan_daerah}** | Auto-update dari Google Drive setiap 5 menit")

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Jumlah Daerah", f"{fmt_id(len(awp_sub), 0)} Daerah")
k2.metric("Rata-rata Kelengkapan", f"{fmt_id(df_ring['Pct_Sudah'].mean(), 1)}%")
k3.metric("Alokasi Hibah 2027", f"Rp {fmt_id(awp_sub['ALOKASI HIBAH 2027'].sum() / 1e9, 2)} M")
k4.metric("Usulan On Granting (K1)", f"Rp {fmt_id(awp_sub['USULAN DAERAH ON GRANTING (K1)'].sum() / 1e9, 2)} M")
k5.metric("Dukungan APBD (K3)", f"Rp {fmt_id(awp_sub['DUKUNGAN APBD (K3)'].sum() / 1e9, 2)} M")

st.divider()

# --- TABS ---
tab_utama, tab_anggaran, tab_armada = st.tabs([
    "🗺️ Ringkasan, Peta & Dokumen",
    "💰 Rincian Anggaran & Lahan",
    "🚚 Armada Hulu Hilir (2027–2030)",
])

with tab_utama:
    col_left, col_right = st.columns([1.1, 1.2])

    with col_left:
        st.subheader("📍 Peta Lokasi Usulan TPST")
        valid_map = coord_sub.dropna(subset=["lat", "lon"]).copy()
        if not valid_map.empty:
            if is_filtered:
                center_lat = float(valid_map["lat"].iloc[0])
                center_lon = float(valid_map["lon"].iloc[0])
                zoom_val = 11
            else:
                center_lat = -2.5
                center_lon = 118.0
                zoom_val = 4

            fig_map = px.scatter_map(
                valid_map,
                lat="lat",
                lon="lon",
                hover_name="Daerah_Clean",
                hover_data=["Status", "Titik Koordinat"],
                center={"lat": center_lat, "lon": center_lon},
                zoom=zoom_val,
                height=380,
            )
            fig_map.update_traces(marker=dict(size=12, color="#ef4444"))
            fig_map.update_layout(map_style="open-street-map", margin=dict(l=0, r=0, t=0, b=0))
            st.plotly_chart(fig_map, use_container_width=True)
            if is_filtered:
                st.caption(f"Titik Koordinat: {valid_map['Titik Koordinat'].iloc[0]}")
        else:
            st.info("Titik koordinat belum tersedia untuk pilihan ini.")

        st.subheader("📋 Rincian Daerah Terpilih")
        if not awp_sub.empty:
            r = awp_sub.iloc[0]
            lahan_txt = lahan_sub.iloc[0]["Status"] if not lahan_sub.empty else "Belum tercatat"
            gab_txt = gab_sub.iloc[0]["Status Offtaker"] if not gab_sub.empty else "Belum tercatat"
            info_df = pd.DataFrame({
                "Parameter": [
                    "Daerah",
                    "Status AWP",
                    "Alokasi Hibah 2027",
                    "Usulan K1",
                    "Usulan K2",
                    "Dukungan APBD (K3)",
                    "Status Lahan",
                    "Status Offtaker",
                ],
                "Keterangan": [
                    r["Daerah_Clean"] if is_filtered else "Semua Daerah (30 Daerah)",
                    str(r.get("Status", "-")) if is_filtered else "-",
                    f"Rp {fmt_id(awp_sub['ALOKASI HIBAH 2027'].sum(), 0)}",
                    f"Rp {fmt_id(awp_sub['USULAN DAERAH ON GRANTING (K1)'].sum(), 0)}",
                    f"Rp {fmt_id(awp_sub['USULAN BELANJA KEMENDAGRI (K2)'].sum(), 0)}",
                    f"Rp {fmt_id(awp_sub['DUKUNGAN APBD (K3)'].sum(), 0)}",
                    str(lahan_txt) if is_filtered else "Lihat tab Rincian Anggaran & Lahan",
                    str(gab_txt) if is_filtered else "Lihat sheet teknis",
                ],
            })
            render_table(info_df)

    with col_right:
        st.subheader("📈 Kelengkapan per Dokumen (Jumlah Daerah)")
        df_melt = df_ring.melt(
            id_vars=["Dokumen"],
            value_vars=["Sudah Mengumpulkan", "Draft (belum ttd)", "BELUM Mengumpulkan"],
            var_name="Status",
            value_name="Jumlah",
        )
        fig_dok = px.bar(
            df_melt,
            x="Jumlah",
            y="Dokumen",
            color="Status",
            orientation="h",
            barmode="stack",
            color_discrete_map={
                "Sudah Mengumpulkan": "#16a34a",
                "Draft (belum ttd)": "#eab308",
                "BELUM Mengumpulkan": "#dc2626",
            },
            height=440,
        )
        fig_dok.update_layout(yaxis={"categoryorder": "total ascending"}, legend=dict(orientation="h", y=-0.18))
        st.plotly_chart(fig_dok, use_container_width=True)

        st.subheader("📝 Catatan Lahan & Tindak Lanjut")
        if not lahan_sub.empty:
            render_table(lahan_sub[["Daerah_Clean", "Status", "Update Progress dan Permasalahan"]].head(10))

with tab_anggaran:
    st.subheader("Rincian Usulan AWP per Daerah (K1, K2, K3)")
    fig_awp = px.bar(
        awp_sub,
        x="Daerah_Clean",
        y=[
            "USULAN DAERAH ON GRANTING (K1)",
            "USULAN BELANJA KEMENDAGRI (K2)",
            "DUKUNGAN APBD (K3)",
        ],
        barmode="group",
        height=420,
    )
    fig_awp.update_layout(xaxis_tickangle=-40, xaxis_title="Daerah")
    st.plotly_chart(fig_awp, use_container_width=True)

    render_table(
        awp_sub[[
            "Daerah_Clean",
            "ALOKASI HIBAH 2027",
            "USULAN DAERAH ON GRANTING (K1)",
            "USULAN BELANJA KEMENDAGRI (K2)",
            "DUKUNGAN APBD (K3)",
            "Status",
        ]]
    )

with tab_armada:
    st.subheader("Usulan Armada Hulu Hilir (2027–2030)")
    if not df_armada.empty:
        arm_agg = (
            arm_sub.groupby("Alat Angkut", as_index=False)[["2027", "2028", "2029", "2030", "Total (2027-2030)"]]
            .sum()
            .sort_values("Total (2027-2030)", ascending=False)
        )
        fig_arm = px.bar(
            arm_agg,
            x="Alat Angkut",
            y=["2027", "2028", "2029", "2030"],
            barmode="stack",
            height=400,
        )
        fig_arm.update_layout(xaxis_tickangle=-30, xaxis_title="Jenis Alat Angkut")
        st.plotly_chart(fig_arm, use_container_width=True)
        render_table(arm_agg)
    else:
        st.info("Data armada belum tersedia pada sheet terkait.")
