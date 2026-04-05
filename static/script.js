const urlInput = document.getElementById('url-input');
const parseBtn = document.getElementById('parse-btn');
const loading = document.getElementById('loading');
const errorMsg = document.getElementById('error-msg');
const resultCard = document.getElementById('result-card');

let currentVideoId = null;

// 解析按钮点击
parseBtn.addEventListener('click', handleParse);

// 回车解析
urlInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') handleParse();
});

// 粘贴自动解析
urlInput.addEventListener('paste', () => {
    setTimeout(handleParse, 100);
});

async function handleParse() {
    const input = urlInput.value.trim();
    if (!input) {
        showError('请粘贴抖音视频链接');
        return;
    }

    hideError();
    hideResult();
    showLoading();
    setButtonLoading(true);

    try {
        const resp = await fetch('/api/parse', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url: input }),
        });

        const data = await resp.json();

        if (!resp.ok) {
            throw new Error(data.detail || '解析失败，请稍后重试');
        }

        showResult(data);
    } catch (e) {
        if (e.name === 'TypeError') {
            showError('网络连接失败，请检查网络');
        } else {
            showError(e.message);
        }
    } finally {
        hideLoading();
        setButtonLoading(false);
    }
}

function showResult(info) {
    currentVideoId = info.video_id;

    const cover = document.getElementById('video-cover');
    const title = document.getElementById('video-title');
    const author = document.getElementById('video-author');
    const avatar = document.getElementById('author-avatar');
    const duration = document.getElementById('video-duration');
    const downloadBtn = document.getElementById('download-btn');

    cover.src = info.cover || '';
    cover.onerror = () => { cover.style.display = 'none'; };
    title.textContent = info.title;
    author.textContent = '@' + info.author;

    if (info.author_avatar) {
        avatar.src = info.author_avatar;
        avatar.style.display = '';
    } else {
        avatar.style.display = 'none';
    }

    if (info.duration > 0) {
        const min = Math.floor(info.duration / 60);
        const sec = info.duration % 60;
        duration.textContent = min > 0
            ? `${min}:${sec.toString().padStart(2, '0')}`
            : `0:${sec.toString().padStart(2, '0')}`;
        duration.style.display = '';
    } else {
        duration.style.display = 'none';
    }

    downloadBtn.href = `/api/download?video_id=${info.video_id}`;
    downloadBtn.setAttribute('download', `${info.title}.mp4`);

    resultCard.classList.remove('hidden');
}

function showLoading() {
    loading.classList.remove('hidden');
}

function hideLoading() {
    loading.classList.add('hidden');
}

function showError(msg) {
    errorMsg.textContent = msg;
    errorMsg.classList.remove('hidden');
}

function hideError() {
    errorMsg.classList.add('hidden');
}

function hideResult() {
    resultCard.classList.add('hidden');
}

function setButtonLoading(isLoading) {
    parseBtn.disabled = isLoading;
    parseBtn.textContent = isLoading ? '解析中...' : '解析';
}
