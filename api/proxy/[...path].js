const BACKEND_BASE_URL = 'https://suarche-backend.vercel.app';

function buildTargetUrl(req) {
  const incomingUrl = new URL(req.url, 'http://localhost');
  const pathParts = req.query.path;
  const targetPath = Array.isArray(pathParts) ? pathParts.join('/') : (pathParts || '');
  const search = incomingUrl.search || '';
  return `${BACKEND_BASE_URL}/${targetPath}${search}`;
}

module.exports = async function handler(req, res) {
  try {
    const targetUrl = buildTargetUrl(req);
    const headers = { ...req.headers };
    delete headers.host;
    delete headers.connection;
    delete headers['content-length'];

    const method = (req.method || 'GET').toUpperCase();
    const body = method === 'GET' || method === 'HEAD'
      ? undefined
      : (typeof req.body === 'string' ? req.body : JSON.stringify(req.body ?? {}));

    const response = await fetch(targetUrl, {
      method,
      headers,
      body,
    });

    res.statusCode = response.status;
    response.headers.forEach((value, key) => {
      if (key.toLowerCase() !== 'transfer-encoding') {
        res.setHeader(key, value);
      }
    });

    const responseText = await response.text();
    res.end(responseText);
  } catch (error) {
    res.statusCode = 500;
    res.setHeader('Content-Type', 'application/json');
    res.end(JSON.stringify({ message: 'Proxy error', error: String(error) }));
  }
};