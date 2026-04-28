# FileVault — Linux Web File Explorer

Web-based file explorer untuk Linux, terhubung via Tailscale.
Login menggunakan username & password server Linux (PAM authentication).

## Fitur
- ✅ Login dengan username/password server Linux (PAM)
- ✅ Browse & navigasi direktori
- ✅ Upload file (drag & drop atau klik)
- ✅ Download file / folder (folder di-zip otomatis)
- ✅ Buat folder baru
- ✅ Hapus file/folder
- ✅ Rename file/folder
- ✅ Move & Copy file/folder
- ✅ Preview teks & gambar di browser
- ✅ Pencarian file
- ✅ Grid & List view
- ✅ Keyboard shortcuts (Del, F2, Ctrl+C, Ctrl+V, Ctrl+A)
- ✅ Context menu klik kanan
- ✅ Info penggunaan disk
- ✅ Responsive — desktop & mobile
- ✅ Akses via Tailscale

---

## Instalasi

### 1. Persyaratan
- Node.js ≥ 16
- npm
- Linux dengan PAM (semua distro modern)
- Tailscale (opsional, untuk akses remote)

### 2. Install dependencies

```bash
# Masuk ke folder project
cd fileexplorer

# Install packages
npm install

# Jika authenticate-pam gagal build, install libpam-dev terlebih dahulu:
# Ubuntu/Debian:
sudo apt-get install libpam0g-dev

# CentOS/RHEL/Fedora:
sudo yum install pam-devel
# atau
sudo dnf install pam-devel

# Lalu install ulang:
npm install
```

### 3. Jalankan server

**PENTING: Harus dijalankan sebagai root (untuk PAM authentication)**

```bash
sudo node server.js
```

Atau dengan PM2 untuk production:

```bash
sudo npm install -g pm2
sudo pm2 start server.js --name filevault
sudo pm2 save
sudo pm2 startup
```

### 4. Akses

- **Lokal:**      http://localhost:3000
- **Tailscale:**  http://<tailscale-ip>:3000
- **Semua IP:**   http://0.0.0.0:3000

### 5. Custom port & host

```bash
PORT=8080 HOST=100.x.x.x sudo node server.js
```

---

## Konfigurasi Tailscale

1. Install Tailscale di server:
```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
```

2. Dapatkan IP Tailscale server:
```bash
tailscale ip -4
# contoh: 100.64.0.5
```

3. Akses dari device lain yang terhubung Tailscale:
```
http://100.64.0.5:3000
```

---

## Keamanan

- Session JWT dengan expiry 24 jam
- Hanya user sistem yang valid yang bisa login
- Tidak ada akun terpisah — gunakan akun Linux Anda

**Rekomendasi untuk production:**
- Jalankan di belakang reverse proxy (nginx) dengan HTTPS
- Batasi akses hanya dari Tailscale network
- Set `JWT_SECRET` di environment:
  ```bash
  JWT_SECRET=rahasia-panjang-anda sudo node server.js
  ```

---

## Keyboard Shortcuts

| Shortcut | Aksi |
|----------|------|
| `Del` | Hapus item terpilih |
| `F2` | Rename item terpilih |
| `Ctrl+C` | Copy |
| `Ctrl+V` | Paste |
| `Ctrl+A` | Pilih semua |
| `Backspace` | Naik ke direktori parent |

---

## Struktur File

```
fileexplorer/
├── server.js       ← Backend Express + API
├── package.json    ← Dependencies
├── README.md       ← Dokumentasi ini
└── public/
    └── index.html  ← Frontend SPA
```
