/* Konfigurasi SIMANGGA versi web. Kunci "publishable" Supabase memang boleh publik:
 * aplikasi hanya bisa memanggil fungsi sm_* yang memeriksa token login sendiri (supabase/web_api.sql). */
window.SIMANGGA_CONFIG = {
  supabaseUrl: "https://fzkmkkpnliykbxdmjdch.supabase.co",
  supabaseKey: "sb_publishable_KInGI-fiBAv1L3A9u_equg_CA3Uscty",
};
window.LocalAPIReady = new Promise((r) => (window.__resolveLocalAPI = r));
