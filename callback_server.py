from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

PORT = 80


class OAuthCallbackHandler(BaseHTTPRequestHandler):

  def do_GET(self):
    parsed_url = urlparse(self.path)

    if parsed_url.path == "/callback":
      query_params = parse_qs(parsed_url.query)
      auth_code = query_params.get("auth_code", [None])[0]
      error = query_params.get("error", [None])[0]

      self.send_response(200)
      self.send_header("Content-type", "text/html")
      self.end_headers()

      if auth_code:
        print("\n" + "=" * 50)
        print(f"AUTHORIZATION CODE: {auth_code}")
        print("=" * 50 + "\n")
        self.wfile.write(
            b"<h1>Authorization successful!</h1><p>Check your terminal for"
            b" the code. You can close this window.</p>"
        )
      elif error:
        print(f"\nOAuth Error: {error}\n")
        self.wfile.write(
            f"<h1>Authorization failed</h1><p>Error: {error}</p>".encode()
        )
      else:
        self.wfile.write(b"<h1>No authorization code found in URL.</h1>")
    else:
      self.send_response(404)
      self.end_headers()

  # Suppress default HTTP request logs to keep the terminal output clean
  def log_message(self, format, *args):
    pass


if __name__ == "__main__":
  server = HTTPServer(("localhost", PORT), OAuthCallbackHandler)
  print(f"Listening for OAuth callback on http://localhost:{PORT}/callback ...")
  try:
    server.serve_forever()
  except KeyboardInterrupt:
    print("\nShutting down server.")
    server.server_close()
