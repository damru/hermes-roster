"""Provider adapters: one class per model provider, all with the same interface, so adding a provider is one class and one registry entry.

An adapter knows where its catalog is, how to fetch it, and how to turn its raw payload into `Entry` dicts
(id, name, pin/pout in $ per million tokens, free, tools, vision, ctx, skip). Everything after that (scores, tiers, cost, selection) is provider-agnostic.
"""
import json, re, urllib.request


class Provider:
    """Interface of a provider. Subclasses set `name`, `hermes`, `key_env`, `url`, optionally `list_prices`, and implement `entries`."""
    name = hermes = key_env = url = None
    list_prices = {}

    def fetch(self, key=None, timeout=60):
        """GETs the raw catalog. The key (Authorization: Bearer) is optional: the header is only sent when one is provided."""
        req = urllib.request.Request(self.url, headers={'Accept': 'application/json', **({'Authorization': f'Bearer {key}'} if key else {})})
        with urllib.request.urlopen(req, timeout=timeout) as r: return json.load(r)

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
    name, hermes, key_env = 'nous', 'nous', 'NOUS_API_KEY'
    url = 'https://inference-api.nousresearch.com/v1/models'
    list_prices = {'upstage/solar-mini-4-5': (0.10, 0.40), 'tencent/hy4': (0.83, 2.50), 'upstage/solar-pro-4-contributor': (0.30, 1.20),
                   'google/gemini-3.7-flash': (1.50, 7.50), 'upstage/solar-pro4': (0.30, 1.20)}


class OpenRouter(OpenAIStyle):
    name, hermes, key_env = 'openrouter', 'openrouter', 'OPENROUTER_API_KEY'
    url = 'https://openrouter.ai/api/v1/models?limit=500'


PROVIDERS = {p.name: p for p in (Nous(), OpenRouter())}
