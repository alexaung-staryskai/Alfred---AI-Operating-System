/* Agent-OS phone app service worker: keeps the app's own files (the shell) so the app can open
   and say "Can't reach the computer" when it is away. It never stores answers, cards or anything
   from /phone/api/. Licensed under the Apache License, Version 2.0. */
'use strict';
var CACHE = 'aios-shell-v5';
var SHELL = ['/', '/index.html', '/app.js', '/style.css', '/manifest.webmanifest', '/icon.svg'];

self.addEventListener('install', function (e) {
  e.waitUntil(caches.open(CACHE).then(function (c) { return c.addAll(SHELL); }).then(function () { return self.skipWaiting(); }));
});

self.addEventListener('activate', function (e) {
  e.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});

self.addEventListener('fetch', function (e) {
  var url = new URL(e.request.url);
  if (url.origin !== self.location.origin || e.request.method !== 'GET') return;
  if (url.pathname.indexOf('/phone/api/') === 0) return;          // data always comes from the computer, never a cache
  var page = url.pathname === '/' || url.pathname === '/p' || url.pathname === '/verify' || url.pathname === '/index.html';
  var key = page ? '/index.html' : url.pathname;
  if (SHELL.indexOf(key) < 0) return;
  // The computer first, so updates arrive; the saved shell only when it can't be reached.
  e.respondWith(fetch(e.request).then(function (r) {
    if (r.ok) { var copy = r.clone(); caches.open(CACHE).then(function (c) { c.put(key, copy); }); }
    return r;
  }).catch(function () { return caches.match(key); }));
});
