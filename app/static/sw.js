// Never cache authenticated pages or responses.
self.addEventListener('fetch', event => {
  if (event.request.mode === 'navigate') {
    event.respondWith(fetch(event.request).catch(() => new Response(
      '<meta charset="utf-8"><title>LabSmart</title><h2>Интернэт холболтоо шалгана уу.</h2><a href="/">Дахин холбогдох</a>',
      {headers:{'Content-Type':'text/html; charset=utf-8'}})));
  }
});
