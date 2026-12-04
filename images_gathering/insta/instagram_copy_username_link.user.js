// ==UserScript==
// @name         Instagram - Copy Username + Link
// @namespace    AIxFun
// @version      1.0.0
// @description  Ctrl+Shift+F copies the current Instagram page as a linked username followed by a comma and space.
// @match        https://www.instagram.com/*
// @match        https://instagram.com/*
// @run-at       document-idle
// @grant        none
// ==/UserScript==

(function () {
    'use strict';

    const usernamePattern = /^[\w.]{1,30}$/;
    const instagramUrlPattern = /^https:\/\/(?:www\.)?instagram\.com\//;
    const mediaPathPattern = /^\/(?:p|reel|reels|tv)\/([\w-]+)\/?$/;
    const reservedPaths = new Set([
        'about', 'accounts', 'api', 'challenge', 'developer', 'direct', 'directory',
        'emails', 'explore', 'graphql', 'legal', 'oauth', 'p', 'press', 'privacy',
        'reel', 'reels', 'stories', 'terms', 'tv', 'web'
    ]);
    const profileTabs = new Set(['reels', 'tagged', 'guides', 'followers', 'following']);

    function profileUsername(pathname) {
        const [, username = '', tab, extra] = pathname.replace(/\/$/, '').split('/');
        if (!usernamePattern.test(username) || reservedPaths.has(username.toLowerCase())) return '';
        return tab === undefined || (profileTabs.has(tab) && extra === undefined) ? username : '';
    }

    function mediaUsername(shortcode) {
        const dialog = document.querySelector('[role="dialog"] article');
        const links = dialog
            ? dialog.querySelectorAll('header a[href], a[rel="author"][href]')
            : document.querySelectorAll('main header a[href], main a[rel="author"][href]');
        for (const link of links) {
            if (!instagramUrlPattern.test(link.href)) continue;
            const username = profileUsername(new URL(link.href).pathname);
            if (username) return username;
        }

        // Instagram can retain the previous page's metadata during client-side navigation.
        const ogUrl = document.querySelector('meta[property="og:url"]')?.content;
        if (!instagramUrlPattern.test(ogUrl || '') || new URL(ogUrl).pathname.match(mediaPathPattern)?.[1] !== shortcode) return '';
        const description = document.querySelector('meta[property="og:description"]')?.content;
        return description?.match(/^[^:\n]*\bcomments?\s*-\s*([\w.]{1,30})\s+on\s/i)?.[1] || '';
    }

    document.addEventListener('keydown', async function (event) {
        if (!event.ctrlKey || !event.shiftKey || event.altKey || event.metaKey ||
            event.key.toLowerCase() !== 'f') return;

        const profile = profileUsername(location.pathname);
        const story = location.pathname.match(/^\/stories\/([\w.]{1,30})(?:\/\d+)?\/?$/i)?.[1];
        const routeUsername = profile || (story?.toLowerCase() === 'highlights' ? '' : story);
        const media = location.pathname.match(mediaPathPattern);
        if (!routeUsername && !media) return;

        event.preventDefault();
        event.stopPropagation();
        if (event.repeat) return;

        const username = media ? mediaUsername(media[1]) : routeUsername;
        if (!username) {
            showNotification('Could not detect Instagram username');
            return;
        }

        const link = document.createElement('a');
        link.href = location.href;
        link.textContent = username;
        const plainText = `${username}, `;

        try {
            const item = new ClipboardItem({
                'text/html': new Blob([`${link.outerHTML}, `], { type: 'text/html' }),
                'text/plain': new Blob([plainText], { type: 'text/plain' })
            });
            await navigator.clipboard.write([item]);
            showNotification(`Copied: ${username},`);
        } catch (error) {
            console.error('Instagram username link copy failed:', error);
            try {
                await navigator.clipboard.writeText(plainText);
                showNotification(`Copied as text: ${username},`);
            } catch (fallbackError) {
                console.error('Instagram plain-text copy failed:', fallbackError);
                showNotification('Clipboard copy failed');
            }
        }
    }, true);

    function showNotification(message) {
        document.getElementById('instagram-copy-username-notification')?.remove();
        const notification = document.createElement('div');
        notification.id = 'instagram-copy-username-notification';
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
