"""Provider adapters: one class per model provider, all with the same interface, so adding a provider is one class and one registry entry.

An adapter knows where its catalog is, how to fetch it, and how to turn its raw payload into `Entry` dicts
(id, name, pin/pout in $ per million tokens, free, tools, vision, ctx, skip, optionally prov). Everything after that (scores, tiers, cost, selection) is provider-agnostic.
"""
import gzip, json, re, urllib.request


def http_json(url, key=None, timeout=60):
    """GETs a JSON document, gzip-compressed on the wire, with a client User-Agent (some hosts refuse urllib's). The key, when given, goes in `Authorization: Bearer`."""
    req = urllib.request.Request(url, headers={'Accept': 'application/json', 'Accept-Encoding': 'gzip', 'User-Agent': 'hermes-roster', **({'Authorization': f'Bearer {key}'} if key else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
        return json.loads(gzip.decompress(body) if r.headers.get('Content-Encoding') == 'gzip' else body)


class Provider:
    """Interface of a provider. Subclasses set `name`, `hermes` (its name in Hermes configs), `key_env` (None when no key is needed), `label`, `source` (one sentence for the page), `platform` (the site linked in the page footer), `url` (the catalog endpoint), optionally `list_prices`, and implement `entries`."""
    name = hermes = key_env = label = source = platform = url = None
    list_prices = {}

    def fetch(self, key=None, timeout=60):
        """GETs the raw catalog, gzip-compressed on the wire. The key (Authorization: Bearer) is optional: the header is only sent when one is provided."""
        return http_json(self.url, key, timeout)

    def entries(self, raw):
        """Raw catalog -> list of Entry dicts: id, name, pin, pout, free, tools, vision, ctx, skip (None, or the reason the model is left out)."""
        raise NotImplementedError


class OpenAIStyle(Provider):
    """Catalogs shaped like OpenAI-compatible `/v1/models` with per-token `pricing` and `architecture` (Nous, OpenRouter)."""

    def skip(self, m):
        """Reason a model is not a candidate (not a text model, or an alias, batch, region or TEE duplicate of another entry), else None."""
        mid = m['id']
        if 'embeddings' in m['architecture']['modality']: return 'embeddings excluded'
        if mid.endswith(':batch') or mid.startswith('~'): return 'aliases/batch merged'
        if re.search(r'\((US|EU|TEE)\)', m['name']) or re.search(r':(US|EU|tee)$', mid) or (':' in mid and not mid.endswith(':free')): return 'region/TEE variant merged'
        return None

    def entries(self, raw):
        out = []
        for m in raw['data']:
            mid = m['id']
            out.append(dict(
                id=mid, name=re.sub(r'\s*\((free)\)', '', m['name'].split(': ', 1)[-1], flags=re.I),
                pin=float(m['pricing'].get('prompt') or 0)*1e6, pout=float(m['pricing'].get('completion') or 0)*1e6,
                free=mid.endswith(':free'), tools='tools' in (m.get('supported_parameters') or []),
                vision='image' in m['architecture']['input_modalities'], ctx=m.get('context_length') or 0, skip=self.skip(m)))
        return out


class Nous(OpenAIStyle):
    name, hermes, key_env, label = 'nous', 'nous', 'NOUS_API_KEY', 'Nous'
    source = 'Public API of the Nous portal, prices in $ per million tokens; promos flagged.'
    url = 'https://inference-api.nousresearch.com/v1/models'
    platform = 'https://portal.nousresearch.com/'
    list_prices = {'upstage/solar-mini-4-5': (0.10, 0.40), 'tencent/hy4': (0.83, 2.50), 'upstage/solar-pro-4-contributor': (0.30, 1.20),
                   'google/gemini-3.7-flash': (1.50, 7.50), 'upstage/solar-pro4': (0.30, 1.20)}


class OpenRouter(OpenAIStyle):
    name, hermes, key_env, label = 'openrouter', 'openrouter', 'OPENROUTER_API_KEY', 'OpenRouter'
    source = 'OpenRouter API: per-token prices converted to $ per million, tools and vision read from the catalog.'
    url = 'https://openrouter.ai/api/v1/models?limit=500'
    platform = 'https://openrouter.ai/'


_dump = {}


def new_refresh():
    """Forgets the shared models.dev download: called at the start of each refresh, so a long-running process never rebuilds from an old catalog."""
    _dump.clear()


class ModelsDev(Provider):
    """A provider read from the models.dev catalog (https://models.dev/api.json, no key): list prices in $ per million tokens, native model ids.
    `source_id` is the provider key in that file; `publisher` the lab of its models when `canonical_model_id` does not name it (None: the provider itself)."""
    key_env = None
    url = 'https://models.dev/api.json'
    source_id = publisher = None
    source = 'models.dev community catalog: list prices in $ per million tokens, native model ids.'

    def fetch(self, key=None, timeout=60):
        """The provider's entry of models.dev; the 7 MB file is downloaded once per refresh (see `new_refresh`) and shared by every provider reading it."""
        if self.url not in _dump: _dump[self.url] = super().fetch(key, timeout)
        return _dump[self.url][self.source_id]

    def skip(self, m, free):
        """Reason a model is not a candidate (deprecated, not text in/out, unpriced), else None. A price of 0 is only trusted on `-free` ids."""
        cost = m.get('cost') or {}
        if m.get('status') == 'deprecated': return 'deprecated'
        if m.get('type') or 'text' not in (m.get('modalities') or {}).get('output', []): return 'not a text model'
        if 'input' not in cost or 'output' not in cost or (not free and not cost['input'] and not cost['output']): return 'unpriced'
        return None

    def entries(self, raw):
        out = []
        for mid, m in raw['models'].items():
            cost, free = m.get('cost') or {}, mid.endswith(('-free', ':free'))
            out.append(dict(
                id=mid, name=re.sub(r'\s*(\(latest\)|\(?free\)?)$', '', m['name'], flags=re.I).strip(),
                pin=float(cost.get('input') or 0), pout=float(cost.get('output') or 0), free=free, tools=bool(m.get('tool_call')),
                vision='image' in (m.get('modalities') or {}).get('input', []), ctx=(m.get('limit') or {}).get('context') or 0,
                prov=(m.get('canonical_model_id') or '').split('/')[0] or self.publisher or self.name, skip=self.skip(m, free)))
        return out


class Anthropic(ModelsDev):
    name, hermes, label, source_id, publisher = 'anthropic', 'anthropic', 'Anthropic', 'anthropic', 'anthropic'
    platform = 'https://www.anthropic.com/'


class OpenAI(ModelsDev):
    name, hermes, label, source_id, publisher = 'openai', 'openai-api', 'OpenAI', 'openai', 'openai'
    platform = 'https://platform.openai.com/'


class Mistral(ModelsDev):
    name, hermes, label, source_id, publisher = 'mistral', 'custom:mistral', 'Mistral', 'mistral', 'mistralai'
    platform = 'https://console.mistral.ai/'


class Google(ModelsDev):
    name, hermes, label, source_id, publisher = 'google', 'gemini', 'Google', 'google', 'google'
    platform = 'https://aistudio.google.com/'


class OpenCodeZen(ModelsDev):
    name, hermes, label, source_id = 'opencode', 'opencode-zen', 'OpenCode Zen', 'opencode'
    platform = 'https://opencode.ai/'


class OpenCodeGo(ModelsDev):
    name, hermes, label, source_id = 'opencode-go', 'opencode-go', 'OpenCode Go', 'opencode-go'
    platform = 'https://opencode.ai/'


PROVIDERS = {p.name: p for p in (Nous(), OpenRouter(), Anthropic(), OpenAI(), Mistral(), Google(), OpenCodeZen(), OpenCodeGo())}
