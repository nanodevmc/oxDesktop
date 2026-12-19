document.addEventListener('DOMContentLoaded', () => {
  // Syntax highlighting
  if (window.Prism) {
    window.Prism.highlightAll();
  }

  // Mobile drawer navigation
  const toggleBtn = document.getElementById('mobile-menu-toggle');
  const sidebar = document.querySelector('.sidebar');
  const backdrop = document.getElementById('sidebar-backdrop');

  if (toggleBtn && sidebar && backdrop) {
    const setMenuOpen = (isOpen, restoreFocus = false) => {
      sidebar.classList.toggle('open', isOpen);
      backdrop.classList.toggle('active', isOpen);
      toggleBtn.classList.toggle('active', isOpen);
      toggleBtn.setAttribute('aria-expanded', String(isOpen));
      document.body.classList.toggle('menu-open', isOpen);
      const main = document.getElementById('main-content');
      if (main) main.inert = isOpen;
      if (restoreFocus) toggleBtn.focus();
    };

    toggleBtn.addEventListener('click', () => {
      setMenuOpen(!sidebar.classList.contains('open'));
    });
    backdrop.addEventListener('click', () => setMenuOpen(false, true));
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && sidebar.classList.contains('open')) {
        setMenuOpen(false, true);
      }
    });
    window.matchMedia('(min-width: 861px)').addEventListener('change', (event) => {
      if (event.matches) setMenuOpen(false);
    });

    sidebar.querySelectorAll('a').forEach(link => {
      link.addEventListener('click', () => {
        if (sidebar.classList.contains('open')) setMenuOpen(false);
      });
    });
  }

  // Copy button & clean container for code blocks
  document.querySelectorAll('pre').forEach(pre => {
    const code = pre.querySelector('code');
    if (!code) return;

    const wrapper = document.createElement('div');
    wrapper.className = 'code-block-wrapper';
    pre.parentNode.insertBefore(wrapper, pre);
    wrapper.appendChild(pre);

    const header = document.createElement('div');
    header.className = 'code-header';
    let lang = 'code';
    for (const c of code.classList) {
      if (c.startsWith('language-')) {
        lang = c.replace('language-', '');
        break;
      }
    }
    header.innerHTML = `<span>${lang}</span><button class="btn-copy"><svg aria-hidden="true" focusable="false" viewBox="0 0 24 24"><path fill="currentColor" d="M19 21H8V7h11m0-2H8a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2m-3-4H4a2 2 0 0 0-2 2v14h2V3h12V1Z"/></svg><span>Копировать</span></button>`;
    wrapper.insertBefore(header, pre);

    const btn = header.querySelector('.btn-copy');
    const label = btn.querySelector('span');
    let resetTimer;
    btn.type = 'button';
    label.setAttribute('aria-live', 'polite');
    btn.addEventListener('click', async () => {
      try {
        if (!navigator.clipboard) throw new Error('Clipboard unavailable');
        await navigator.clipboard.writeText(code.innerText);
        btn.classList.add('copied');
        label.innerText = 'Скопировано';
      } catch (_) {
        btn.classList.remove('copied');
        label.innerText = 'Не удалось скопировать';
      }
      clearTimeout(resetTimer);
      resetTimer = setTimeout(() => {
        btn.classList.remove('copied');
        label.innerText = 'Копировать';
      }, 2000);
    });
  });

  // Ensure all tables are wrapped in a responsive scroll container
  document.querySelectorAll('table').forEach(table => {
    if (!table.parentElement.classList.contains('table-container')) {
      const container = document.createElement('div');
      container.className = 'table-container';
      table.parentNode.insertBefore(container, table);
      container.appendChild(table);
    }
  });

  // Client-side search filter in sidebar
  const searchInput = document.getElementById('sidebar-search');
  if (searchInput) {
    searchInput.addEventListener('input', (e) => {
      const q = e.target.value.toLowerCase().trim();
      document.querySelectorAll('.sidebar-links li').forEach(li => {
        const text = li.innerText.toLowerCase();
        if (!q || text.includes(q)) {
          li.style.display = '';
        } else {
          li.style.display = 'none';
        }
      });
    });
  }

  // Highlight active link in sidebar
  const currentPath = window.location.pathname.split('/').pop() || 'index.html';
  document.querySelectorAll('.sidebar-links a').forEach(a => {
    const href = a.getAttribute('href');
    if (href === currentPath || (currentPath === '' && href === 'index.html')) {
      a.classList.add('active');
      a.setAttribute('aria-current', 'page');
    }
  });

  // Dynamic release version in footer (updated via version.json and cached for 2 hours)
  const initFooterVersion = () => {
    const el = document.getElementById('footer-version') || document.querySelector('.footer-version');
    if (!el) return;

    const CACHE_KEY = 'ox_docs_version_cache';
    const CACHE_TTL_MS = 2 * 60 * 60 * 1000; // 2 hours

    const applyVersion = (data) => {
      if (!data || !data.version) return;
      let url = 'https://github.com/nanodevmc/oxDesktop/releases';
      try {
        const candidate = new URL(data.html_url);
        if (candidate.protocol === 'https:' && candidate.hostname === 'github.com') {
          url = candidate.href;
        }
      } catch (_) {}
      const link = document.createElement('a');
      link.href = url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = 'oxDesktop v' + data.version;
      el.replaceChildren(link);
    };

    // Check localStorage cache first
    try {
      const cached = localStorage.getItem(CACHE_KEY);
      if (cached) {
        const parsed = JSON.parse(cached);
        if (Date.now() - parsed.timestamp < CACHE_TTL_MS) {
          applyVersion(parsed.data);
          return;
        }
      }
    } catch (_) {}

    // Fetch version.json from docs site
    fetch('version.json?_t=' + Date.now())
      .then(r => r.ok ? r.json() : Promise.reject())
      .catch(() => {
        // Fallback to GitHub API if version.json is unreachable
        return fetch('https://api.github.com/repos/nanodevmc/oxDesktop/releases?per_page=5')
          .then(r => r.json())
          .then(releases => {
            const rel = releases.find(r => /^[vV]?\d+(?:\.\d+){2,}$/.test(r.tag_name) && !r.draft && !r.prerelease);
            if (!rel) return null;
            return {
              version: rel.tag_name.replace(/^[vV]/, ''),
              html_url: rel.html_url
            };
          });
      })
      .then(data => {
        if (data) {
          applyVersion(data);
          try {
            localStorage.setItem(CACHE_KEY, JSON.stringify({ timestamp: Date.now(), data }));
          } catch (_) {}
        }
      })
      .catch(() => {});
  };

  initFooterVersion();
});
