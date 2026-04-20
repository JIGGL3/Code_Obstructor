// app.js - UI-only replacement
// Sends code + options to a backend obfuscation service (e.g. Flask at http://localhost:5000/obfuscate).
// The obfuscation logic is NOT in this file.

function setupUI() {
    const input = document.getElementById('input');
    const output = document.getElementById('output');
    const obfuscateBtn = document.getElementById('obfuscate');
    const obfuscateAgainBtn = document.getElementById('obfuscate-again');
    const seedEl = document.getElementById('seed');
    const randSeedBtn = document.getElementById('randomize-seed');
    const fileInput = document.getElementById('file-input');
    const clearInput = document.getElementById('clear-input');
    const loadExample = document.getElementById('load-example');
    const copyOutput = document.getElementById('copy-output');
    const downloadOutput = document.getElementById('download-output');
    const outFile = document.getElementById('outfile');
    const copyCompile = document.getElementById('copy-compile');

    // checkboxes
    const renameIdentifiers = document.getElementById('rename-identifiers');
    const insertJunk = document.getElementById('insert-junk');
    const opaquePredicates = document.getElementById('opaque-predicates');
    const obfuscateStringsChk = document.getElementById('obfuscate-strings');
    const maskNumbersChk = document.getElementById('mask-numbers');

    // URL of the obfuscation service
    // Change to your server address/port if different.
    const OBFUSCATOR_URL = 'http://localhost:5000/obfuscate';

    function getSeed() {
        const v = parseInt(seedEl.value, 10);
        return Number.isFinite(v) ? v : undefined;
    }

    // Build the config object that the Python server expects
    function buildConfig(reuseSeed) {
        return {
            seed: reuseSeed ? getSeed() : undefined,
            renameIdentifiers: !!(renameIdentifiers && renameIdentifiers.checked),
            insertJunk: !!(insertJunk && insertJunk.checked),
            opaquePredicates: !!(opaquePredicates && opaquePredicates.checked),
            obfuscateStrings: !!(obfuscateStringsChk && obfuscateStringsChk.checked),
            maskNumbers: !!(maskNumbersChk && maskNumbersChk.checked)
        };
    }

    // Main function: send source + config to backend and display result
    async function runObfuscate(reuseSeed) {
        const payload = {
            source: input.value || '',
            config: buildConfig(reuseSeed)
        };

        // simple UI affordance
        const oldText = obfuscateBtn ? obfuscateBtn.textContent : null;
        if (obfuscateBtn) obfuscateBtn.textContent = 'Obfuscating...';

        try {
            const res = await fetch(OBFUSCATOR_URL, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });

            if (!res.ok) {
                let msg = `Server returned ${res.status} ${res.statusText}`;
                try {
                    const err = await res.json();
                    if (err && err.message) msg += `: ${err.message}`;
                } catch (_) {}
                throw new Error(msg);
            }

            const json = await res.json();
            // Expecting { code: "...", seed: 12345 }
            seedEl.value = String(json.seed);
            output.value = json.code || '';
            // feedback
            if (obfuscateBtn) {
                obfuscateBtn.textContent = 'Obfuscated';
                setTimeout(() => { if (obfuscateBtn) obfuscateBtn.textContent = oldText || 'Obfuscate'; }, 900);
            }
        } catch (err) {
            console.error('Obfuscation failed:', err);
            alert('Obfuscation failed. Make sure the obfuscator server is running at:\n' + OBFUSCATOR_URL + '\n\nSee console for details.');
            if (obfuscateBtn) obfuscateBtn.textContent = oldText || 'Obfuscate';
        }
    }

    // Wire buttons
    if (obfuscateBtn) obfuscateBtn.addEventListener('click', () => runObfuscate(false));
    if (obfuscateAgainBtn) obfuscateAgainBtn.addEventListener('click', () => runObfuscate(true));

    if (randSeedBtn) {
        randSeedBtn.addEventListener('click', () => {
            const seed = Math.floor(Math.random()*0xffffffff) >>> 0;
            seedEl.value = String(seed);
        });
    }

    if (fileInput) {
        fileInput.addEventListener('change', (e) => {
            const file = e.target.files && e.target.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = () => { input.value = String(reader.result || ''); };
            reader.readAsText(file);
        });
    }

    if (clearInput) {
        clearInput.addEventListener('click', () => { input.value = ''; });
    }

    if (loadExample) {
        loadExample.addEventListener('click', () => {
            input.value = `#include <bits/stdc++.h>\nusing namespace std;\n\nint add(int a, int b) {\n    int s = a + b;\n    return s;\n}\n\nint main() {\n    int x = 5, y = 7;\n    cout << add(x, y) << \"\\n\";\n    return 0;\n}\n`;
        });
    }

    if (copyOutput) {
        copyOutput.addEventListener('click', async () => {
            try {
                await navigator.clipboard.writeText(output.value || '');
                const prev = copyOutput.textContent;
                copyOutput.textContent = 'Copied!';
                setTimeout(() => { copyOutput.textContent = prev || 'Copy'; }, 1000);
            } catch (e) {
                console.warn('Clipboard copy failed', e);
                alert('Copy failed — your browser may block clipboard access.');
            }
        });
    }

    if (downloadOutput) {
        downloadOutput.addEventListener('click', () => {
            const blob = new Blob([output.value || ''], { type: 'text/plain;charset=utf-8' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            const name = (outFile && outFile.value && outFile.value.trim()) ? outFile.value.trim() : 'obfuscated.cpp';
            a.download = name;
            document.body.appendChild(a);
            a.click();
            a.remove();
            URL.revokeObjectURL(url);
        });
    }

    // Update compile help based on filename
    function refreshCompileHelp() {
        const name = (outFile && outFile.value && outFile.value.trim()) ? outFile.value.trim() : 'obfuscated.cpp';
        const exe = name.replace(/\.(?:cc|cpp|cxx|c\+\+|txt|hpp|h)$/i, '') || 'program';
        const help = document.getElementById('compile-help');
        if (help) {
            help.textContent = `g++ -O2 -std=c++17 ${name} -o ${exe}.exe\n./${exe}.exe`;
        }
    }
    if (outFile) {
        outFile.addEventListener('input', refreshCompileHelp);
        refreshCompileHelp();
    }

    if (copyCompile) {
        copyCompile.addEventListener('click', async () => {
            const help = document.getElementById('compile-help');
            if (!help) return;
            try {
                await navigator.clipboard.writeText(help.textContent || '');
                const prev = copyCompile.textContent;
                copyCompile.textContent = 'Copied!';
                setTimeout(() => { copyCompile.textContent = prev || 'Copy command'; }, 1000);
            } catch (e) {
                console.warn('Copy compile failed', e);
            }
        });
    }

    // basic keyboard shortcut: Ctrl+Enter to obfuscate (no seed reuse)
    document.addEventListener('keydown', (ev) => {
        if ((ev.ctrlKey || ev.metaKey) && ev.key === 'Enter') {
            ev.preventDefault();
            runObfuscate(false);
        }
    });
}

document.addEventListener('DOMContentLoaded', setupUI);
