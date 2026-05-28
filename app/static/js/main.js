// Flash message auto-dismiss
document.addEventListener('DOMContentLoaded', function () {
    var flashes = document.querySelectorAll('.flash');
    flashes.forEach(function (el) {
        setTimeout(function () {
            el.style.transition = 'opacity 0.5s';
            el.style.opacity = '0';
            setTimeout(function () { el.remove(); }, 500);
        }, 4000);
    });
});

// Close modal on Escape key
document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
        var modal = document.getElementById('editModal');
        if (modal && modal.style.display === 'flex') {
            modal.style.display = 'none';
        }
        var dropdown = document.getElementById('userDropdown');
        if (dropdown) {
            dropdown.classList.remove('show');
        }
    }
});

// User dropdown toggle
function toggleUserMenu(event) {
    event.stopPropagation();
    var dropdown = document.getElementById('userDropdown');
    dropdown.classList.toggle('show');
}

// Close dropdown when clicking outside
document.addEventListener('click', function () {
    var dropdown = document.getElementById('userDropdown');
    if (dropdown) {
        dropdown.classList.remove('show');
    }
});

// File drag & drop
var uploadArea = document.getElementById('fileUploadArea');
if (uploadArea) {
    uploadArea.addEventListener('dragover', function (e) {
        e.preventDefault();
        this.style.borderColor = 'var(--primary)';
        this.style.background = 'var(--primary-light)';
    });
    uploadArea.addEventListener('dragleave', function () {
        this.style.borderColor = 'var(--border)';
        this.style.background = '';
    });
    uploadArea.addEventListener('drop', function (e) {
        e.preventDefault();
        this.style.borderColor = 'var(--border)';
        this.style.background = '';
        var input = this.querySelector('.file-input');
        if (input && e.dataTransfer.files.length > 0) {
            input.files = e.dataTransfer.files;
            input.dispatchEvent(new Event('change'));
        }
    });
}

// Autocomplete for app name input
var suggestTimer = null;
var suggestDropdown = document.getElementById('nameSuggestions');

function handleNameInput(value) {
    clearTimeout(suggestTimer);
    if (!suggestDropdown) return;
    if (!value || value.trim().length < 1) {
        suggestDropdown.style.display = 'none';
        return;
    }
    suggestTimer = setTimeout(function () {
        fetch('/search?q=' + encodeURIComponent(value.trim()))
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!data || data.length === 0) {
                    suggestDropdown.style.display = 'none';
                    return;
                }
                var PLATFORM_ICONS = {
                    'Windows': '/static/icons/platform-windows.svg',
                    'macOS': '/static/icons/platform-macos.svg',
                    'Android': '/static/icons/platform-android.svg',
                    'iOS': '/static/icons/platform-ios.svg',
                    'Linux': '/static/icons/platform-linux.svg'
                };
                var html = '';
                data.forEach(function (item) {
                    var iconHtml = '';
                    var iconPath = PLATFORM_ICONS[item.platform];
                    if (iconPath) {
                        iconHtml = '<img src="' + iconPath + '" class="platform-inline-icon" width="16" height="16" alt="">';
                    }
                    html += '<div class="suggest-item" onclick="selectSuggestion(\'' +
                        item.name.replace(/'/g, "\\'") + '\')">' +
                        '<span class="suggest-name">' + item.name + '</span>' +
                        '<span class="suggest-platform">' + iconHtml + item.platform + '</span>' +
                        '</div>';
                });
                suggestDropdown.innerHTML = html;
                suggestDropdown.style.display = 'block';
            })
            .catch(function () {
                suggestDropdown.style.display = 'none';
            });
    }, 200);
}

function selectSuggestion(name) {
    document.getElementById('name').value = name;
    if (suggestDropdown) suggestDropdown.style.display = 'none';
}

// Close suggestions on outside click
document.addEventListener('click', function (e) {
    if (suggestDropdown && !e.target.closest('.autocomplete-wrapper')) {
        suggestDropdown.style.display = 'none';
    }
});

// Broken icon fallback: external URL → try repair (binary extraction) → letter avatar
document.addEventListener('error', function (e) {
    var img = e.target;
    if (!img || img.tagName !== 'IMG') return;
    if (!img.classList.contains('app-icon')) return;
    if (img.dataset.fallbackHandled) return;
    img.dataset.fallbackHandled = '1';

    var oldSrc = img.src || '';

    function showLetterAvatar() {
        var letter = (img.dataset.fallback || '?').charAt(0).toUpperCase();
        var color = img.dataset.color || '#6366F1';
        var size = 128;
        var svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + size + '" height="' + size + '" viewBox="0 0 ' + size + ' ' + size + '">' +
            '<rect width="' + size + '" height="' + size + '" rx="' + (size / 4) + '" fill="' + color + '"/>' +
            '<text x="' + (size / 2) + '" y="' + (size / 2) + '" text-anchor="middle" dy=".1em" ' +
            'font-family="Arial,sans-serif" font-size="' + (size / 2) + '" font-weight="bold" fill="#ffffff">' + letter + '</text>' +
            '</svg>';
        img.src = 'data:image/svg+xml,' + encodeURIComponent(svg);
    }

    // For external URLs, try server-side repair (binary extraction) first
    if (oldSrc.indexOf('http') === 0) {
        var appId = img.dataset.appId;
        if (appId) {
            showLetterAvatar();
            fetch('/app/' + appId + '/repair-icon')
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    if (data.icon_path && data.icon_path !== oldSrc) {
                        img.src = data.icon_path + '?t=' + Date.now();
                    }
                })
                .catch(function () {});
            return;
        }
    }

    // Local or no app-id: direct letter avatar
    showLetterAvatar();
}, true);
