"""Complete contracts shared by the CLI regression tests."""

BREAK = "breaking"
PASS = "non_breaking"
OK = {"responses": {"200": {"description": "OK"}}}
BASE = {"$ref": "#/components/pathItems/Base"}
Q = {"in": "query", "name": "q", "required": True, "schema": {"type": "string"}}
REQUEST = "/requestBody/content/application~1json/schema"
RESPONSE = "/responses/200/content/application~1json/schema"


def document(item, components=None, *, version="3.1.1", path="/x"):
    return {
        "openapi": version,
        "info": {"title": "Test", "version": "1"},
        "paths": {path: item},
        "components": components or {},
    }


def exchange(response, schema, components=None, *, version="3.1.1", stream=False):
    media_type = "application/json-seq" if stream else "application/json"
    media = schema if stream else {"schema": schema}
    content = {"content": {media_type: media}}
    if response:
        item = {"get": {"responses": {"200": {"description": "OK", **content}}}}
    else:
        item = {"post": {**OK, "requestBody": content}}
    return document(item, components, version=version)
