# obfuscator.py
# Python port of the obfuscation features from your app.js:
# - Mulberry32 PRNG
# - identifier renaming (best-effort via regex)
# - junk code insertion
# - opaque predicates
# - numeric literal masking
# - string obfuscation (with inserted decoder helper)
#
# Note: This is a heuristic converter — C++ parsing is still best-effort.
# python -m http.server 8000
# http://127.0.0.1:8000

import re
import math
from typing import Dict, Tuple, List
from dataclasses import dataclass

# -------------------------
# Small deterministic PRNG (Mulberry32 port)
# -------------------------
class Mulberry32:
    def __init__(self, seed: int):
        # ensure 32-bit unsigned
        self.t = seed & 0xffffffff

    def rand(self) -> float:
        # port of JS mulberry32 algorithm using 32-bit mask
        self.t = (self.t + 0x6D2B79F5) & 0xffffffff
        r = (self.t ^ (self.t >> 15)) * (1 | self.t)
        r = r & 0xffffffff
        r = r ^ (r + ((r ^ (r >> 7)) * (61 | r) & 0xffffffff))
        r = r & 0xffffffff
        return ((r ^ (r >> 14)) & 0xffffffff) / 4294967296.0

    def randint(self, a:int, b:int) -> int:
        return a + int(self.rand() * (b - a + 1))

# -------------------------
# Helpers
# -------------------------
CPP_KEYWORDS = set([
    'alignas','alignof','and','and_eq','asm','auto','bitand','bitor','bool','break','case','catch',
    'char','char8_t','char16_t','char32_t','class','compl','concept','const','consteval','constexpr',
    'constinit','const_cast','continue','co_await','co_return','co_yield','decltype','default',
    'delete','do','double','dynamic_cast','else','enum','explicit','export','extern','false','float',
    'for','friend','goto','if','inline','int','long','mutable','namespace','new','noexcept','not',
    'not_eq','nullptr','operator','or','or_eq','private','protected','public','register','reinterpret_cast',
    'requires','return','short','signed','sizeof','static','static_assert','static_cast','struct','switch',
    'template','this','thread_local','throw','true','try','typedef','typeid','typename','union',
    'unsigned','using','virtual','void','volatile','wchar_t','while','xor','xor_eq',
    'std','cout','cin','cerr','clog','endl'
])
CPP_BUILTIN_TYPES = set(['int','long','short','float','double','bool','void','char','wchar_t','size_t','ptrdiff_t','nullptr_t','signed','unsigned','auto'])

SYLLABLES = ['zo','qa','mi','ta','re','lo','fu','ke','ni','bo','sa','ve','di','xu','po','ga','ha','ri','ne','ko']

def gen_name(prefix: str, rng: Mulberry32) -> str:
    parts = 2 + int(rng.rand() * 3)
    out = prefix
    for _ in range(parts):
        out += SYLLABLES[int(rng.rand() * len(SYLLABLES)) % len(SYLLABLES)]
    return out

def escape_regex(s: str) -> str:
    return re.escape(s)

# -------------------------
# Splitting into code / string / comment / preprocessor segments
# -------------------------
@dataclass
class Segment:
    kind: str  # 'code', 'string', 'comment', 'pp'
    text: str

def split_by_strings_and_comments(src: str) -> List[Segment]:
    out = []
    i = 0
    n = len(src)
    while i < n:
        # preprocessor (only if at line start)
        if (i == 0 or src[i-1] == '\n') and src[i] == '#':
            j = src.find('\n', i+1)
            end = n if j == -1 else j+1
            out.append(Segment('pp', src[i:end]))
            i = end
            continue
        if src.startswith('/*', i):
            j = src.find('*/', i+2)
            end = n if j == -1 else j+2
            out.append(Segment('comment', src[i:end]))
            i = end
            continue
        if src.startswith('//', i):
            j = src.find('\n', i+2)
            end = n if j == -1 else j+1
            out.append(Segment('comment', src[i:end]))
            i = end
            continue
        if src[i] in ('"', "'"):
            quote = src[i]
            j = i + 1
            while j < n:
                if src[j] == '\\':
                    j += 2
                    continue
                if src[j] == quote:
                    j += 1
                    break
                j += 1
            end = j
            out.append(Segment('string', src[i:end]))
            i = end
            continue
        # code chunk until next special
        j = i
        while j < n:
            # stop if next char starts comment/string/pp
            if (j == 0 or src[j-1] == '\n') and src[j] == '#':
                break
            if src.startswith('/*', j) or src.startswith('//', j) or src[j] in ('"', "'"):
                break
            j += 1
        out.append(Segment('code', src[i:j]))
        i = j
    return out

def strip_strings_and_comments(src: str) -> str:
    return ''.join(seg.text if seg.kind == 'code' else ' ' * len(seg.text) for seg in split_by_strings_and_comments(src))

def strip_preprocessor_lines(src: str) -> str:
    return re.sub(r'(^|\n)[ \t]*#[^\n]*', lambda m: ' ' * len(m.group(0)), src)

# -------------------------
# Identifier extraction & renaming
# -------------------------
def extract_renamable_identifiers(source: str) -> List[str]:
    stripped = strip_preprocessor_lines(strip_strings_and_comments(source))
    out = set()
    # type-like tokens (best-effort)
    TYPE = r'(?:int|long|short|float|double|bool|char|auto|size_t|std::string|string)'
    PTRREF = r'[\s\*&:<>,]*'
    NAME = r'([A-Za-z_][A-Za-z0-9_]*)'
    decl_regex = re.compile(r'\b' + TYPE + r'\b' + PTRREF + r'\s+' + NAME + r'(?=\s*(?:[=,;\)\{]))')
    for m in decl_regex.finditer(stripped):
        out.add(m.group(1))
    # also capture simple function parameters: (...) before '{'
    # simple heuristic: find patterns like "TYPE NAME" inside parentheses before '{'
    param_regex = re.compile(r'\b' + TYPE + r'\b' + PTRREF + r'\s+' + NAME)
    # scan for parentheses blocks before a function body
    paren_iter = re.finditer(r'\([^\)]*\)\s*\{', stripped)
    for pm in paren_iter:
        block = pm.group(0)
        for mm in param_regex.finditer(block):
            out.add(mm.group(1))
    return sorted(out)

def build_rename_map(source: str, rng: Mulberry32) -> Dict[str, str]:
    rename_map = {}
    candidates = extract_renamable_identifiers(source)
    for idn in candidates:
        if idn in CPP_KEYWORDS: continue
        if idn in CPP_BUILTIN_TYPES: continue
        if idn == 'main': continue
        if idn.startswith('std::'): continue
        if re.match(r'^_[A-Z]', idn): continue
        if idn in ('cout','cin','cerr','endl','clog'): continue
        if idn not in rename_map:
            rename_map[idn] = gen_name('_v', rng)
    return rename_map

def apply_rename_map(source: str, rename_map: Dict[str,str]) -> str:
    if not rename_map:
        return source
    segments = split_by_strings_and_comments(source)
    out = []
    # compile combined regex? We'll replace identifiers one-by-one for simplicity
    for seg in segments:
        if seg.kind != 'code':
            out.append(seg.text)
        else:
            text = seg.text
            for frm, to in rename_map.items():
                text = re.sub(r'\b' + escape_regex(frm) + r'\b', to, text)
            out.append(text)
    return ''.join(out)

# -------------------------
# Find function bodies (using stripped view for braces matching)
# returns list of (body_start_index, body_end_index) into original source
# -------------------------
def find_function_bodies(source: str) -> List[Tuple[int,int]]:
    view = strip_preprocessor_lines(strip_strings_and_comments(source))
    ranges = []
    i = 0
    n = len(view)
    while i < n:
        paren = view.find(')', i)
        if paren == -1:
            break
        j = paren + 1
        while j < n and view[j].isspace():
            j += 1
        if j >= n or view[j] != '{':
            i = paren + 1
            continue
        # found a '{' starting function body candidate
        depth = 0
        k = j
        while True:
            if k >= n:
                break
            ch = view[k]
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    k += 1
                    break
            k += 1
        if depth == 0:
            # Need to map these positions back to original source indices.
            # Simpler approach: find the corresponding '{' location in original source by searching nearby substring.
            # We'll extract substring of view[j:k] and find its first occurrence in stripped original index.
            snippet = view[j:k]
            # Now find snippet in the original source (after stripping comments/strings similarly) - approx mapping:
            stripped_original = strip_preprocessor_lines(strip_strings_and_comments(source))
            idx = stripped_original.find(snippet)
            if idx != -1:
                # map chunk in stripped_original back to original by searching for the substring of same text
                # We'll try to find the corresponding brace positions in original source directly.
                # Find the position of the first '{' after some anchor: search for the '(' before '{' in original.
                # To avoid complex mapping, as a practical heuristic, search for the first '{' in original source
                # that corresponds textually; we will fallback to scanning original to find occurrences.
                # Simpler robust approach: find every '{' in original source, then try to locate matching '}' using same brace counting,
                # but ensure that the portion between them has the same brace-normalized whitespace collapsed text as snippet.
                # For performance and simplicity here, we'll do a simple scan in original and match braces while skipping strings/comments.
                orig = source
                # find jth '{' in stripped_original offset to choose candidate - compute char offset in stripped_original
                # find location of snippet occurrence position in stripped_original
                start_pos = stripped_original.find(snippet)
                if start_pos != -1:
                    # count number of characters up to the '{' in stripped view -> find first '{' inside snippet in view
                    try:
                        first_brace_in_snippet = snippet.index('{')
                        # compute absolute position in stripped_original
                        brace_abs = start_pos + first_brace_in_snippet
                        # Now find corresponding position in original by walking original and stripped in tandem
                        o_i = 0
                        s_i = 0
                        while o_i < len(orig) and s_i < brace_abs:
                            seglen = 1
                            # advance one char in original, but when original has a string/comment/preprocessor we skip whole seg
                            # we'll reconstruct stripped_original on the fly isn't trivial; fallback approach:
                            o_i += 1
                            s_i += 1
                        # Finally, search forward from o_i for the brace and matching close brace in original, skipping strings/comments
                        start_brace = orig.find('{', o_i)
                        if start_brace == -1:
                            i = k
                            continue
                        # find the matching closing brace in original accounting strings/comments
                        depth2 = 0
                        q = start_brace
                        while q < len(orig):
                            ch2 = orig[q]
                            # naive skip strings/comments to avoid counting braces inside them
                            if orig.startswith('/*', q):
                                q2 = orig.find('*/', q+2)
                                q = len(orig) if q2 == -1 else q2+2
                                continue
                            if orig.startswith('//', q):
                                q2 = orig.find('\n', q+2)
                                q = len(orig) if q2 == -1 else q2+1
                                continue
                            if ch2 == '"' or ch2 == "'":
                                quote = ch2
                                q += 1
                                while q < len(orig):
                                    if orig[q] == '\\':
                                        q += 2
                                        continue
                                    if orig[q] == quote:
                                        q += 1
                                        break
                                    q += 1
                                continue
                            if ch2 == '{':
                                depth2 += 1
                            elif ch2 == '}':
                                depth2 -= 1
                                if depth2 == 0:
                                    ranges.append((start_brace+1, q))  # inside body indices
                                    break
                            q += 1
                    except ValueError:
                        pass
        i = k
    return ranges

# -------------------------
# Insert junk code
# -------------------------
def insert_junk_code(source: str, rng: Mulberry32) -> str:
    junk_func = ("\n// junk function (dead code)\n"
                 f"static inline int {gen_name('junk_', rng)}(int x){{\n"
                 "    int s = 0;\n"
                 "    for(int i=0;i<3;i++){ s += (x ^ i) & 1; }\n"
                 "    if((s*s - s*s)==0){ return s; }\n"
                 "    return s + x;\n}\n")
    # Insert after includes if present
    m = re.search(r'(#include[\s\S]*?\n)(?!#include)', source)
    if m:
        idx = m.end(1)
        source = source[:idx] + junk_func + source[idx:]
    else:
        source = junk_func + source

    # Inject small junk blocks inside function bodies
    bodies = find_function_bodies(source)
    if not bodies:
        return source
    # We'll work on original string with offsets
    offset = 0
    for (start, end) in bodies:
        s = start + offset
        e = end + offset
        body = source[s:e]
        # optionally add top block
        if rng.rand() < 0.6:
            v1 = gen_name('u', rng)
            top = f"\n    do{{ int {v1}=0; for(int i=0;i<1;i++){{ {v1}+=i; }} }}while(0);\n"
            body = top + body
        # before returns
        def repl_return(match):
            if rng.rand() < 0.5:
                v2 = gen_name('u', rng)
                return f"do{{ int {v2}=0; for(int i=0;i<1;i++){{ {v2}+=i; }} }}while(0);\n    return"
            return "return"
        body = re.sub(r'\breturn\b', repl_return, body)
        source = source[:s] + body + source[e:]
        offset += len(body) - (e - s)
    return source

# -------------------------
# Opaque predicates
# -------------------------
def add_opaque_predicates(source: str, rng: Mulberry32) -> str:
    bodies = find_function_bodies(source)
    if not bodies:
        return source
    offset = 0
    for (start, end) in bodies:
        s = start + offset
        e = end + offset
        body = source[s:e]
        if rng.rand() < 0.6:
            a = 1 + rng.randint(0, 999)
            b = 1 + rng.randint(0, 999)
            top = f"\n    do{{ if((({a}*{b})-({a}*{b}))==0){{ /* opaque */ }} }}while(0);\n"
            body = top + body
        # insert before returns
        def repl_return(match):
            if rng.rand() < 0.5:
                a = 1 + rng.randint(0, 999)
                b2 = 1 + rng.randint(0, 999)
                return f"do{{ if((({a}*{b2})-({a}*{b2}))==0){{ /* opaque */ }} }}while(0);\n    return"
            return "return"
        body = re.sub(r'\breturn\b', repl_return, body)
        source = source[:s] + body + source[e:]
        offset += len(body) - (e - s)
    return source

# -------------------------
# String obfuscation (insert decoder and replace literal strings)
# -------------------------
def ensure_string_decoder_inserted(source: str) -> str:
    helper = (
        "\n// string decode helper\n"
        "static inline std::string _dec(const unsigned char* e, size_t n, unsigned char k){\n"
        "    std::string s; s.resize(n);\n"
        "    for(size_t i=0;i<n;i++){ s[i] = char(e[i]^k); }\n"
        "    return s;\n}\n"
    )
    m = re.search(r'(#include[\s\S]*?\n)(?!#include)', source)
    if m:
        idx = m.end(1)
        return source[:idx] + helper + source[idx:]
    return helper + source

def encode_string_literal(raw: str, rng: Mulberry32) -> str:
    # raw includes the quotes. We'll extract inside and unescape basic escapes similar to JS port.
    inner = raw[1:-1]
    key = 1 + int(rng.rand() * 254)
    unescaped = (inner
        .replace('\\n', '\n').replace('\\t', '\t').replace('\\r', '\r')
        .replace('\\\\', '\\').replace('\\"', '"').replace("\\'", "'"))
    if len(unescaped) == 1:
        b = (ord(unescaped[0]) ^ key) & 0xff
        return f"(char)({b} ^ {key})"
    bytes_list = [ (ord(ch) ^ key) & 0xff for ch in unescaped ]
    hex_str = ''.join(f'\\x{b:02x}' for b in bytes_list)
    n = len(bytes_list)
    return f"_dec((const unsigned char*)\"{hex_str}\", {n}, {key})"

def obfuscate_strings(source: str, rng: Mulberry32) -> str:
    segments = split_by_strings_and_comments(source)
    need_helper = False
    out_parts = []
    for seg in segments:
        if seg.kind == 'string':
            need_helper = True
            out_parts.append(encode_string_literal(seg.text, rng))
        else:
            out_parts.append(seg.text)
    out = ''.join(out_parts)
    if need_helper:
        return ensure_string_decoder_inserted(out)
    return out

# -------------------------
# Numeric literal masking
# -------------------------
def mask_numeric_literals(source: str, rng: Mulberry32) -> str:
    segments = split_by_strings_and_comments(source)
    out = []
    for seg in segments:
        if seg.kind != 'code':
            out.append(seg.text)
        else:
            # simple integer masking: avoid decimals with dots, capture 1-10 digits
            def repl(m):
                d = m.group(1)
                if rng.rand() < 0.5:
                    return f"({d}+0)"
                else:
                    return f"({d}*1)"
            masked = re.sub(r'(?<!\.)\b([0-9]{1,10})\b(?!\.)', repl, seg.text)
            out.append(masked)
    return ''.join(out)

# -------------------------
# Main obfuscate function (public)
# -------------------------
import random
def obfuscate_cpp(source: str, config: dict) -> dict:
    # seed handling
    provided_seed = config.get('seed')
    if isinstance(provided_seed, int):
        seed = provided_seed & 0xffffffff
    else:
        seed = random.getrandbits(32) & 0xffffffff
    rng = Mulberry32(seed)

    out = source

    if config.get('insertJunk'):
        out = insert_junk_code(out, rng)

    if config.get('renameIdentifiers'):
        rename_map = build_rename_map(out, rng)
        out = apply_rename_map(out, rename_map)

    if config.get('maskNumbers'):
        out = mask_numeric_literals(out, rng)

    if config.get('obfuscateStrings'):
        out = obfuscate_strings(out, rng)

    if config.get('opaquePredicates'):
        out = add_opaque_predicates(out, rng)

    if not out.endswith('\n'):
        out += '\n'
    return {'code': out, 'seed': seed}