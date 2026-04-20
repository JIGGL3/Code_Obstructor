from flask import Flask, request, jsonify
from flask_cors import CORS           # <- add this
from obfuscator import obfuscate_cpp

app = Flask(__name__)
CORS(app)  # allow cross-origin requests (development)

@app.route('/obfuscate', methods=['POST'])
def obfuscate_endpoint():
    data = request.get_json(force=True)
    source = data.get('source', '')
    config = data.get('config', {})
    normalized = {
        'seed': config.get('seed'),
        'renameIdentifiers': bool(config.get('renameIdentifiers')),
        'insertJunk': bool(config.get('insertJunk')),
        'opaquePredicates': bool(config.get('opaquePredicates')),
        'obfuscateStrings': bool(config.get('obfuscateStrings')),
        'maskNumbers': bool(config.get('maskNumbers')),
    }
    result = obfuscate_cpp(source, normalized)
    return jsonify(result)

if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5000, debug=True)
