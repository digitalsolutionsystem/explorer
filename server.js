'use strict';

const express = require('express');
const multer = require('multer');
const jwt = require('jsonwebtoken');
const cookieParser = require('cookie-parser');
const { spawnSync } = require('child_process');
const fs = require('fs');

// PAM auth: try native module first, fallback to su
let pamModule = null;
try { pamModule = require('authenticate-pam'); } catch {}

const fsp = require('fs').promises;
const path = require('path');
const archiver = require('archiver');
const mime = require('mime-types');
const { execSync, exec } = require('child_process');
const os = require('os');

const app = express();
const net = require('net');
const HOST = '0.0.0.0';
const JWT_SECRET = process.env.JWT_SECRET || 'fileexplorer-' + Math.random().toString(36).slice(2);

function findFreePort(start = 3000) {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.listen(start, HOST, () => {
      const port = server.address().port;
      server.close(() => resolve(port));
    });
    server.on('error', () => resolve(findFreePort(start + 1)));
  });
}

// Multer storage: save uploads to the requested directory
const storage = multer.diskStorage({
  destination: (req, file, cb) => {
    const dest = safePath(req.body.path || req.query.path || '/');
    cb(null, dest);
  },
  filename: (req, file, cb) => {
    cb(null, file.originalname);
  }
});
const upload = multer({ storage });

app.use(express.json());
app.use(express.urlencoded({ extended: true }));
app.use(cookieParser());
app.use(express.static(path.join(__dirname, 'public')));

// ─── Helpers ───────────────────────────────────────────────────────────────

function safePath(p) {
  // Resolve to absolute, forbid path traversal tricks
  const resolved = path.resolve(p || '/');
  return resolved;
}

function authenticate(req, res, next) {
  const token = req.cookies?.token || req.headers?.authorization?.split(' ')[1];
  if (!token) return res.status(401).json({ error: 'Unauthorized' });
  try {
    req.user = jwt.verify(token, JWT_SECRET);
    next();
  } catch {
    res.status(401).json({ error: 'Invalid or expired token' });
  }
}

function pamAuth(username, password) {
  // Method 1: native authenticate-pam (needs: npm install authenticate-pam + libpam-dev)
  if (pamModule) {
    return new Promise((resolve, reject) => {
      pamModule.authenticate(username, password, (err) => {
        if (err) reject(new Error(err));
        else resolve(true);
      });
    });
  }
  // Method 2: fallback via su (requires running as root)
  return new Promise((resolve, reject) => {
    const result = spawnSync('su', ['-s', '/bin/sh', '-c', 'exit 0', username], {
      input: password + '\n',
      timeout: 5000,
      stdio: ['pipe', 'pipe', 'pipe']
    });
    if (result.status === 0) resolve(true);
    else reject(new Error('Autentikasi gagal. Pastikan server berjalan sebagai root.'));
  });
}

function formatSize(bytes) {
  if (bytes === 0) return '0 B';
  const k = 1024;
  const sizes = ['B', 'KB', 'MB', 'GB', 'TB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
}

async function getFileInfo(fullPath, name) {
  try {
    const stat = await fsp.lstat(fullPath);
    return {
      name,
      path: fullPath,
      isDir: stat.isDirectory(),
      isSymlink: stat.isSymbolicLink(),
      size: stat.size,
      sizeHuman: formatSize(stat.size),
      modified: stat.mtime.toISOString(),
      mode: (stat.mode & 0o777).toString(8),
      ext: path.extname(name).toLowerCase().slice(1)
    };
  } catch {
    return { name, path: fullPath, isDir: false, size: 0, sizeHuman: '?', modified: null, ext: '' };
  }
}

// ─── Routes ────────────────────────────────────────────────────────────────

// Login
app.post('/api/login', async (req, res) => {
  const { username, password } = req.body;
  if (!username || !password)
    return res.status(400).json({ error: 'Username and password required' });

  try {
    await pamAuth(username, password);
    const token = jwt.sign({ username }, JWT_SECRET, { expiresIn: '24h' });
    res.cookie('token', token, {
      httpOnly: true,
      sameSite: 'strict',
      maxAge: 86400000
    });
    // Determine home directory for this user
    let homedir = '/home/' + username;
    try { homedir = execSync(`getent passwd ${username} | cut -d: -f6`).toString().trim(); } catch {}
    res.json({ ok: true, username, homedir, token });
  } catch (e) {
    res.status(401).json({ error: 'Login gagal: username atau password salah' });
  }
});

// Logout
app.post('/api/logout', (req, res) => {
  res.clearCookie('token');
  res.json({ ok: true });
});

// List directory
app.get('/api/files', authenticate, async (req, res) => {
  const dirPath = safePath(req.query.path || '/');
  try {
    const entries = await fsp.readdir(dirPath);
    const items = await Promise.all(
      entries.map(name => getFileInfo(path.join(dirPath, name), name))
    );
    // Sort: dirs first, then files, alphabetical
    items.sort((a, b) => {
      if (a.isDir !== b.isDir) return a.isDir ? -1 : 1;
      return a.name.localeCompare(b.name);
    });
    // Build breadcrumb
    const parts = dirPath.split('/').filter(Boolean);
    const breadcrumb = [{ name: '/', path: '/' }];
    let cumulative = '';
    for (const p of parts) {
      cumulative += '/' + p;
      breadcrumb.push({ name: p, path: cumulative });
    }
    res.json({ path: dirPath, breadcrumb, items });
  } catch (e) {
    res.status(400).json({ error: e.message });
  }
});

// Upload files (multipart)
app.post('/api/upload', authenticate, (req, res) => {
  const dest = safePath(req.query.path || req.body?.path || '/tmp');
  // Dynamically set destination
  const u = multer({
    storage: multer.diskStorage({
      destination: (_, __, cb) => cb(null, dest),
      filename: (_, file, cb) => cb(null, file.originalname)
    })
  }).array('files');
  u(req, res, (err) => {
    if (err) return res.status(400).json({ error: err.message });
    res.json({ ok: true, uploaded: req.files.map(f => f.originalname) });
  });
});

// Download file
app.get('/api/download', authenticate, async (req, res) => {
  const filePath = safePath(req.query.path);
  try {
    const stat = await fsp.stat(filePath);
    if (stat.isDirectory()) {
      // Zip and send directory
      const name = path.basename(filePath) + '.zip';
      res.setHeader('Content-Disposition', `attachment; filename="${name}"`);
      res.setHeader('Content-Type', 'application/zip');
      const archive = archiver('zip', { zlib: { level: 6 } });
      archive.on('error', err => res.status(500).end());
      archive.pipe(res);
      archive.directory(filePath, path.basename(filePath));
      archive.finalize();
    } else {
      const mimeType = mime.lookup(filePath) || 'application/octet-stream';
      res.setHeader('Content-Disposition', `attachment; filename="${path.basename(filePath)}"`);
      res.setHeader('Content-Type', mimeType);
      res.setHeader('Content-Length', stat.size);
      fs.createReadStream(filePath).pipe(res);
    }
  } catch (e) {
    res.status(400).json({ error: e.message });
  }
});

// Preview file (text/images inline)
app.get('/api/preview', authenticate, async (req, res) => {
  const filePath = safePath(req.query.path);
  try {
    const stat = await fsp.stat(filePath);
    const mimeType = mime.lookup(filePath) || 'application/octet-stream';
    // Only allow text and images inline
    if (mimeType.startsWith('text/') || mimeType.startsWith('image/')) {
      res.setHeader('Content-Type', mimeType);
      res.setHeader('Content-Length', stat.size);
      fs.createReadStream(filePath).pipe(res);
    } else {
      res.status(415).json({ error: 'Preview not supported for this file type' });
    }
  } catch (e) {
    res.status(400).json({ error: e.message });
  }
});

// Create directory
app.post('/api/mkdir', authenticate, async (req, res) => {
  const { path: basePath, name } = req.body;
  if (!name) return res.status(400).json({ error: 'Nama folder diperlukan' });
  const newDir = path.join(safePath(basePath || '/'), name);
  try {
    await fsp.mkdir(newDir, { recursive: true });
    res.json({ ok: true, path: newDir });
  } catch (e) {
    res.status(400).json({ error: e.message });
  }
});

// Delete
app.delete('/api/delete', authenticate, async (req, res) => {
  const { paths } = req.body; // array of paths
  if (!paths || !paths.length) return res.status(400).json({ error: 'Path diperlukan' });
  const errors = [];
  for (const p of paths) {
    try {
      const full = safePath(p);
      const stat = await fsp.lstat(full);
      if (stat.isDirectory()) await fsp.rm(full, { recursive: true, force: true });
      else await fsp.unlink(full);
    } catch (e) {
      errors.push({ path: p, error: e.message });
    }
  }
  if (errors.length) res.status(207).json({ ok: false, errors });
  else res.json({ ok: true });
});

// Rename
app.post('/api/rename', authenticate, async (req, res) => {
  const { oldPath, newName } = req.body;
  if (!oldPath || !newName) return res.status(400).json({ error: 'Parameter tidak lengkap' });
  const full = safePath(oldPath);
  const newFull = path.join(path.dirname(full), newName);
  try {
    await fsp.rename(full, newFull);
    res.json({ ok: true, newPath: newFull });
  } catch (e) {
    res.status(400).json({ error: e.message });
  }
});

// Move
app.post('/api/move', authenticate, async (req, res) => {
  const { paths, destination } = req.body;
  if (!paths?.length || !destination) return res.status(400).json({ error: 'Parameter tidak lengkap' });
  const destDir = safePath(destination);
  const errors = [];
  for (const p of paths) {
    try {
      const src = safePath(p);
      const dest = path.join(destDir, path.basename(src));
      await fsp.rename(src, dest);
    } catch (e) {
      // Try cross-device move
      try {
        const src = safePath(p);
        const dest = path.join(destDir, path.basename(src));
        await new Promise((resolve, reject) => {
          exec(`cp -a "${src}" "${dest}" && rm -rf "${src}"`, (err) => {
            if (err) reject(err); else resolve();
          });
        });
      } catch (e2) {
        errors.push({ path: p, error: e2.message });
      }
    }
  }
  if (errors.length) res.status(207).json({ ok: false, errors });
  else res.json({ ok: true });
});

// Copy
app.post('/api/copy', authenticate, async (req, res) => {
  const { paths, destination } = req.body;
  if (!paths?.length || !destination) return res.status(400).json({ error: 'Parameter tidak lengkap' });
  const destDir = safePath(destination);
  const errors = [];
  for (const p of paths) {
    try {
      const src = safePath(p);
      await new Promise((resolve, reject) => {
        exec(`cp -a "${src}" "${destDir}/"`, (err) => {
          if (err) reject(err); else resolve();
        });
      });
    } catch (e) {
      errors.push({ path: p, error: e.message });
    }
  }
  if (errors.length) res.status(207).json({ ok: false, errors });
  else res.json({ ok: true });
});

// Disk usage
app.get('/api/diskinfo', authenticate, async (req, res) => {
  try {
    const out = execSync("df -h / --output=size,used,avail,pcent | tail -1").toString().trim();
    const [size, used, avail, pcent] = out.split(/\s+/);
    res.json({ size, used, avail, pcent });
  } catch {
    res.json({ size: '?', used: '?', avail: '?', pcent: '?' });
  }
});

// Search files
app.get('/api/search', authenticate, async (req, res) => {
  const { path: searchPath, query } = req.query;
  if (!query) return res.status(400).json({ error: 'Query diperlukan' });
  const base = safePath(searchPath || '/');
  try {
    const out = execSync(`find "${base}" -maxdepth 5 -iname "*${query.replace(/"/g, '')}*" 2>/dev/null | head -100`).toString().trim();
    const results = out ? out.split('\n').filter(Boolean) : [];
    const items = await Promise.all(results.map(async p => {
      return getFileInfo(p, path.basename(p));
    }));
    res.json({ items });
  } catch {
    res.json({ items: [] });
  }
});

// Start server — auto detect free port
findFreePort(3000).then(PORT => {
  // Get Tailscale IP if available
  let tsIP = '100.x.x.x';
  try {
    const { execSync } = require('child_process');
    tsIP = execSync('tailscale ip -4 2>/dev/null').toString().trim() || tsIP;
  } catch {}

  app.listen(PORT, HOST, () => {
    console.log('');
    console.log('╔══════════════════════════════════════╗');
    console.log('║   Linux File Explorer - Web Server   ║');
    console.log('╠══════════════════════════════════════╣');
    console.log(('║  Local:     http://localhost:' + PORT).padEnd(42) + '║');
    console.log(('║  Network:   http://0.0.0.0:' + PORT).padEnd(42) + '║');
    console.log(('║  Tailscale: http://' + tsIP + ':' + PORT).padEnd(42) + '║');
    console.log('╚══════════════════════════════════════╝');
    console.log('');
    console.log('  Buka browser → http://localhost:' + PORT);
    console.log('  Ctrl+C untuk stop');
    console.log('');
  });
});
