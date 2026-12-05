const { request } = require('node:http');

const API_PATH = /^\/(?:(?:api|oauth|__e2e)(?:\/|$)|(?:healthz|readyz)$)/;

/** Keep API requests on Metro's origin so web sign-in uses its usual cookies. */
function proxyDevApi(port, metro) {
  return (incoming, outgoing, next) => {
    const path = incoming.url;
    if (!API_PATH.test(path?.split('?')[0] ?? '')) {
      metro(incoming, outgoing, next);
      return;
    }

    const upstream = request(
      {
        hostname: '127.0.0.1',
        port,
        path,
        method: incoming.method,
        headers: incoming.headers,
      },
      (response) => {
        outgoing.writeHead(response.statusCode, response.headers);
        response.on('error', (error) => outgoing.destroy(error));
        // Forward live events as they arrive, without buffering the body.
        response.pipe(outgoing);
      },
    );
    upstream.on('error', () => {
      if (outgoing.destroyed) return;
      if (outgoing.headersSent) outgoing.destroy();
      else outgoing.writeHead(502).end('The local Teimerr API is unavailable.');
    });
    outgoing.once('close', () => upstream.destroy());
    incoming.pipe(upstream);
  };
}

module.exports = { proxyDevApi };
