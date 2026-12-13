// ==UserScript==
// @name         Civitai - Copy Model Title + Link
// @namespace    AIxFun
// @version      1.0.0
// @description  Ctrl+Shift+F copies the linked model title followed by a comma and space.
// @match        https://civitai.com/*
// @match        https://www.civitai.com/*
// @match        https://civitai.red/*
// @match        https://civitai.green/*
// @run-at       document-idle
// @grant        none
// ==/UserScript==

(function () {
    'use strict';

    const modelPathPattern = /^\/models\/\d+(?:\/[^/]+)?\/?$/;

    document.addEventListener('keydown', async function (event) {
        if (!event.ctrlKey || !event.shiftKey || event.altKey || event.metaKey ||
            event.key.toLowerCase() !== 'f' || !modelPathPattern.test(location.pathname)) return;

        event.preventDefault();
        event.stopPropagation();
        if (event.repeat) return;

        const heading = document.querySelector('h1') || document.querySelector('.mantine-Title-root');
        const title = heading?.innerText.trim();
        if (!title) {
            showNotification('Could not detect Civitai model title');
            return;
        }

        const link = document.createElement('a');
        link.href = location.href;
        link.textContent = title;
        const plainText = `${title}, `;

        try {
            const item = new ClipboardItem({
                'text/html': new Blob([`${link.outerHTML}, `], { type: 'text/html' }),
                'text/plain': new Blob([plainText], { type: 'text/plain' })
            });
            await navigator.clipboard.write([item]);
            showNotification(`Copied: ${title},`);
        } catch (error) {
            console.error('Civitai model link copy failed:', error);
            try {
                await navigator.clipboard.writeText(plainText);
                showNotification(`Copied as text: ${title},`);
            } catch (fallbackError) {
                console.error('Civitai plain-text copy failed:', fallbackError);
                showNotification('Clipboard copy failed');
            }
        }
    }, true);

    function showNotification(message) {
        document.getElementById('civitai-copy-model-title-notification')?.remove();
        const notification = document.createElement('div');
        notification.id = 'civitai-copy-model-title-notification';
        notification.textContent = message;
        notification.setAttribute('role', 'status');

        Object.assign(notification.style, {
            position: 'fixed',
            bottom: '25px',
            left: '50%',
            transform: 'translateX(-50%)',
            zIndex: '2147483647',
            background: 'rgba(0, 0, 0, 0.85)',
            color: 'white',
            padding: '9px 15px',
            borderRadius: '8px',
            fontSize: '14px',
            fontFamily: 'Arial, sans-serif',
            pointerEvents: 'none'
        });

        document.body.appendChild(notification);
        setTimeout(() => notification.remove(), 1200);
    }
})();
