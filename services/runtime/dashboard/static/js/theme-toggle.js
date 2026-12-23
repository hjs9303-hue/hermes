
        (() => {
            const storageKey = 'hermes-dashboard-theme';
            const apply = (theme, persist = true) => {
                const selected = theme === 'light' ? 'light' : 'dark';
                document.documentElement.dataset.theme = selected;
                const button = document.getElementById('settings-theme-toggle');
                const themeMeta = document.querySelector('meta[name="theme-color"]');
                const isLight = selected === 'light';
                if (button) {
                    const icon = button.querySelector('.settings-theme-icon');
                    const label = document.getElementById('settings-theme-label');
                    const hint = document.getElementById('settings-theme-hint');
                    if (icon) icon.textContent = isLight ? '' : '';
                    if (label) label.textContent = isLight ? '어두운 테마 사용' : '밝은 테마 사용';
                    const hIcon = document.getElementById('settings-header-theme-icon');
                    const hLabel = document.getElementById('settings-header-theme-label');
                    if (hIcon) hIcon.textContent = isLight ? '' : '';
                    if (hLabel) hLabel.textContent = isLight ? '다크 모드' : '라이트 모드';
                    if (hint) hint.textContent = isLight ? '차분한 어두운 화면으로 바꿉니다.' : '눈이 편한 밝은 화면으로 바꿉니다.';
                    button.setAttribute('aria-pressed', String(isLight));
                    button.setAttribute('aria-label', isLight ? '어두운 테마로 전환' : '밝은 테마로 전환');
                }
                if (themeMeta) themeMeta.content = isLight ? '#fffdf9' : '#0b0f19';
                if (persist) {
                    try { localStorage.setItem(storageKey, selected); } catch (_) {}
                }
            };
            const setup = () => {
                let saved = 'dark';
                try { saved = localStorage.getItem(storageKey) || 'dark'; } catch (_) {}
                apply(saved, false);
                window.toggleDashboardTheme = () => apply(document.documentElement.dataset.theme === 'light' ? 'dark' : 'light');
            };
            if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', setup, { once: true });
            else setup();
        })();
    