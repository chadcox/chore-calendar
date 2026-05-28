fetch('/api/config')
  .then(r => r.json())
  .then(cfg => {
    document.title = 'Sign in — ' + cfg.app_name;
    const h = document.getElementById('appTitle');
    if (h) h.textContent = '\u{1F9F9} ' + cfg.app_name;
  })
  .catch(() => {});

document.getElementById('loginForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const btn = document.getElementById('loginBtn');
  const errEl = document.getElementById('loginError');
  const username = document.getElementById('username').value.trim();
  const password = document.getElementById('password').value;
  btn.disabled = true;
  errEl.hidden = true;
  try {
    const res = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify({ username, password }),
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(typeof data.detail === 'string' ? data.detail : 'Sign in failed');
    }
    window.location.href = '/';
  } catch (err) {
    errEl.textContent = err.message;
    errEl.hidden = false;
  } finally {
    btn.disabled = false;
  }
});

document.getElementById('forgotLink').addEventListener('click', async (e) => {
  e.preventDefault();
  const username = prompt('Enter your username for password reset:');
  if (!username) return;
  try {
    const res = await fetch('/api/auth/forgot', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify({ username }),
    });
    const data = await res.json();
    alert(data.message || 'If the user exists, reset instructions sent.');
  } catch (err) {
    alert('Error sending reset request');
  }
});
