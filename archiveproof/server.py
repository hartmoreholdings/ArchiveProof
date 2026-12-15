"""Local web UI: single-file HTML served by stdlib http.server.

Styling: black / charcoal / metallic gold / ivory. No external
assets, no CDN, no tracking — it runs entirely on localhost.
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ArchiveProof — Whole-Archive Contradiction &amp; Timeline Engine</title>
<style>
:root{--black:#0a0a0a;--charcoal:#1c1c1e;--panel:#232326;--gold:#c9a227;
--gold2:#e6c65c;--ivory:#f4efe4;--muted:#b8b2a4;--red:#e0655a;--green:#7fc97f}
*{box-sizing:border-box}body{margin:0;background:var(--black);color:var(--ivory);
font-family:Georgia,'Times New Roman',serif}
header{padding:2.2rem 1.5rem 1.2rem;border-bottom:2px solid var(--gold);text-align:center}
h1{margin:0;font-size:2.2rem;letter-spacing:.14em;color:var(--gold2)}
.sub{color:var(--muted);margin-top:.4rem;font-style:italic}
main{max-width:1080px;margin:0 auto;padding:1.5rem}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:.8rem}
.stat{background:var(--charcoal);border:1px solid #3a3a3e;border-top:3px solid var(--gold);
padding:.9rem;text-align:center}
.stat b{display:block;font-size:1.5rem;color:var(--gold2)}
.stat span{color:var(--muted);font-size:.82rem;text-transform:uppercase;letter-spacing:.08em}
.hero{margin:0 0 1.4rem;background:linear-gradient(160deg,#26221a,#1c1c1e);
border:2px solid var(--gold);padding:1.3rem}
.hero .kicker{color:var(--gold);letter-spacing:.22em;font-size:.8rem;
font-family:Helvetica,Arial,sans-serif;font-weight:bold}
.hero h2{margin:.35rem 0 1rem;font-size:1.7rem;color:var(--ivory)}
table{width:100%;border-collapse:collapse;margin:.8rem 0}
th,td{border:1px solid #3a3a3e;padding:.55rem .8rem;text-align:right}
th:first-child,td:first-child{text-align:left}th{color:var(--gold2)}
.verify{margin:1.4rem 0;background:var(--panel);border:1px solid var(--gold);
padding:1.1rem 1.3rem}
.verify h2{margin:0 0 .4rem;color:var(--gold2)}
h2.section{color:var(--gold2);border-bottom:1px solid #3a3a3e;padding-bottom:.35rem;
margin-top:2.2rem;letter-spacing:.06em}
.card{background:var(--charcoal);border:1px solid #3a3a3e;padding:1rem 1.2rem;margin:.8rem 0}
.card.flagged{border-color:var(--red)}
.vs{display:grid;grid-template-columns:1fr auto 1fr;gap:1rem;align-items:stretch}
@media(max-width:700px){.vs{grid-template-columns:1fr}}
.claim{background:var(--panel);padding:.8rem;border-left:3px solid var(--gold)}
.claim.bad{border-left-color:var(--red)}
.vsmark{align-self:center;color:var(--gold);font-weight:bold;font-size:1.2rem}
blockquote{margin:.5rem 0;color:var(--ivory);font-style:italic}
.cite{color:var(--muted);font-size:.85rem}
.badge{display:inline-block;padding:.12rem .55rem;border-radius:2rem;font-size:.78rem;
font-family:Helvetica,Arial,sans-serif;font-weight:bold}
.ok{background:#1e3a1e;color:var(--green);border:1px solid var(--green)}
.bad{background:#3a1e1e;color:var(--red);border:1px solid var(--red)}
.why{color:var(--muted);margin-top:.6rem}
.timeline{border-left:2px solid var(--gold);margin-left:.6rem;padding-left:1.4rem}
.tl{position:relative;margin:1.1rem 0}
.tl::before{content:'';position:absolute;left:-1.72rem;top:.3rem;width:.6rem;height:.6rem;
border-radius:50%;background:var(--gold)}
.date{color:var(--gold2);font-weight:bold;letter-spacing:.05em}
.err{background:#3a1e1e;border:1px solid var(--red);padding:1rem;white-space:pre-wrap}
footer{color:var(--muted);text-align:center;padding:2rem 1rem;font-size:.85rem}
code{color:var(--gold2)}
</style></head><body>
<header><h1>ARCHIVEPROOF</h1>
<div class="sub">Whole-archive contradiction &amp; timeline engine — the entire archive in
one SubQ Savant request, every quote machine-verified against its source.</div></header>
<main id="app">Loading…</main>
<footer>ArchiveProof · Built with SubQ Savant (4M-token context) · The model proposes,
deterministic code disposes.</footer>
<script>
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const badge=v=>v?'<span class="badge ok">✓ VERIFIED VERBATIM</span>'
               :'<span class="badge bad">✗ FLAGGED — QUOTE NOT IN SOURCE</span>';
const fmt=n=>Number(n||0).toLocaleString('en-US');
fetch('/api/report').then(r=>r.json()).then(d=>{
  const a=d.archive, r=d.analysis, v=r.verification||{}, m=r._meta||{};
  let h='';
  const hero=d.hero;
  if(hero){
    const side=s=>'<div class="claim"><b>'+esc(s.claim)+'</b>'
      +'<blockquote>“'+esc(s.quote)+'”</blockquote>'
      +'<div class="cite">— '+esc(s.doc_id)+'</div>'+badge(s.verified)+'</div>';
    h+='<div class="hero"><div class="kicker">THE ARCHIVE CONTRADICTS ITSELF</div>'
      +'<h2>'+esc(hero.topic)+'</h2><div class="vs">'+side(hero.claim_a)
      +'<div class="vsmark">VS</div>'+side(hero.claim_b)+'</div>'
      +'<div class="why">Why it matters: '+esc(hero.why_it_matters)
      +' Both quotes machine-verified verbatim against their source documents.</div></div>';
  }
  h+='<div class="stats">'
   +[['Documents',fmt(a.documents)],['Words',fmt(a.words)],
     ['Est. tokens (ONE request)',fmt(a.estimated_tokens)],
     ['Of 4M context',a.context_used_percent+'%'],
     ['Est. input cost','$'+Number(a.estimated_input_cost_usd).toFixed(4)],
     ['Mode',esc(m.mode||'live')]]
     .map(x=>'<div class="stat"><b>'+x[1]+'</b><span>'+x[0]+'</span></div>').join('')
   +'</div>';
  if(a.budget_status!=='ok')h+='<div class="err">⚠ Context budget: '+esc(a.budget_status)
    +' — estimated tokens approach/exceed the 4M limit.</div>';
  if(d.error)h+='<div class="err">'+esc(d.error)+'</div>';
  h+='<div class="verify"><h2>🛡 Deterministic citation verification</h2>'
   +'<p>Every quote below was checked character-for-character (whitespace-normalized) '
   +'against the document it cites — no model judgment involved. '
   +'<b>'+fmt(v.quotes_verified)+' / '+fmt(v.quotes_checked)+' quotes verified</b> · '
   +fmt(v.items_verified)+' items verified · '+fmt(v.items_flagged)+' flagged.</p>'
   +(r.summary?'<p><i>'+esc(r.summary)+'</i></p>':'')+'</div>';

  if(d.ablation){
    const ab=d.ablation, c=ab.comparison;
    const row=(label,k)=>'<tr><td>'+label+'</td><td>'+c.full[k].verified
      +'</td><td>'+c.rag[k].verified+'</td></tr>';
    h+='<h2 class="section">Ablation: whole archive vs same-model 64K RAG</h2>'
      +'<div class="card"><p>Same model (subq-savant-1.4), same prompt, same '
      +'verifier. RAG saw '+ab.chunks_retrieved+' of '+ab.chunks_total+' chunks (~'
      +fmt(ab.rag_est_tokens)+' of ~'+fmt(ab.archive_est_tokens)+' est. tokens, '
      +ab.rag_archive_coverage_percent+'% of the archive).</p>'
      +'<table><tr><th>Verified findings</th><th>Whole archive (1 request)</th>'
      +'<th>64K RAG</th></tr>'
      +row('Contradictions','contradictions')+row('Timeline events','timeline')
      +row('Entities','entities')+row('Overlooked facts','overlooked_facts')
      +'<tr><td><b>Total</b></td><td><b>'+c.full.verified_total+'</b></td><td><b>'
      +c.rag.verified_total+'</b></td></tr></table>'
      +(c.contradictions_missed_by_rag.length
        ?'<p>Contradictions RAG missed: '
          +esc(c.contradictions_missed_by_rag.join('; '))+'</p>':'')
      +'</div>';
  }
  h+='<h2 class="section">Contradictions ('+(r.contradictions||[]).length+')</h2>';
  for(const c of r.contradictions||[]){
    const side=s=>'<div class="claim'+(s.verified?'':' bad')+'"><b>'+esc(s.claim)+'</b>'
      +'<blockquote>“'+esc(s.quote)+'”</blockquote>'
      +'<div class="cite">— '+esc(s.doc_id)+'</div>'+badge(s.verified)+'</div>';
    h+='<div class="card'+(c.verified?'':' flagged')+'"><h3>'+esc(c.topic)+' '+badge(c.verified)
      +'</h3><div class="vs">'+side(c.claim_a)+'<div class="vsmark">VS</div>'+side(c.claim_b)
      +'</div><div class="why">Why it matters: '+esc(c.why_it_matters)+'</div></div>';
  }

  h+='<h2 class="section">Timeline ('+(r.timeline||[]).length+')</h2><div class="timeline">';
  for(const t of r.timeline||[])
    h+='<div class="tl"><span class="date">'+esc(t.date)+'</span> '+badge(t.verified)
      +'<div><b>'+esc(t.event)+'</b></div><blockquote>“'+esc(t.quote)
      +'”</blockquote><div class="cite">— '+esc(t.doc_id)+'</div></div>';
  h+='</div>';

  h+='<h2 class="section">Entities &amp; relationships ('+(r.entities||[]).length+')</h2>';
  for(const e of r.entities||[])
    h+='<div class="card'+(e.verified?'':' flagged')+'"><b>'+esc(e.name)+'</b> <span class="cite">('
      +esc(e.type)+')</span> '+badge(e.verified)+'<ul>'
      +(e.relationships||[]).map(x=>'<li>'+esc(x.relation)+' → '+esc(x.target)+'</li>').join('')
      +'</ul><blockquote>“'+esc(e.quote)+'”</blockquote><div class="cite">— '+esc(e.doc_id)+'</div></div>';

  h+='<h2 class="section">Overlooked facts ('+(r.overlooked_facts||[]).length+')</h2>';
  for(const f of r.overlooked_facts||[])
    h+='<div class="card'+(f.verified?'':' flagged')+'"><b>'+esc(f.fact)+'</b> '+badge(f.verified)
      +'<blockquote>“'+esc(f.quote)+'”</blockquote><div class="cite">— '+esc(f.doc_id)
      +'</div><div class="why">Why it matters: '+esc(f.why_it_matters)+'</div></div>';

  h+='<h2 class="section">Archive contents</h2><div class="card">'
    +a.files.map(f=>'<div><code>'+esc(f.doc_id)+'</code> '+esc(f.path)+' — '
      +fmt(f.words)+' words, ~'+fmt(f.estimated_tokens)+' tokens</div>').join('')+'</div>';
  document.getElementById('app').innerHTML=h;
}).catch(e=>{document.getElementById('app').innerHTML='<div class="err">'+esc(e)+'</div>'});
</script></body></html>
"""


def serve(report: dict, host: str = "127.0.0.1", port: int = 8765) -> None:
    payload = json.dumps(report).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 (stdlib naming)
            if self.path in ("/", "/index.html"):
                body, ctype = HTML.encode("utf-8"), "text/html; charset=utf-8"
            elif self.path == "/api/report":
                body, ctype = payload, "application/json"
            else:
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b"not found")
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # keep the console clean
            pass

    server = ThreadingHTTPServer((host, port), Handler)
    print(f"ArchiveProof UI: http://{host}:{port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
