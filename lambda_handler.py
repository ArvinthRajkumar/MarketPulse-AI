from mangum import Mangum

from app.server import app

handler = Mangum(app, api_gateway_base_path="/prod")
