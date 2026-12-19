"""Render the Python scenarios into a portable offline HTML file."""
import json
from pathlib import Path
from dashboard import page, SCENARIOS

if __name__ == "__main__":
    pages = {key: page(key).split("</style>")[1].split("</html>")[0]
             for key in SCENARIOS}
    html = page("healthy").split("</html>")[0]
    script = """
    <script>
    const pages = DATA;
    document.addEventListener('click', e => {
      const link = e.target.closest('a');
      if (!link) return;
      e.preventDefault();
      const key = link.getAttribute('href').split('=')[1];
      document.body.innerHTML = pages[key];
      document.querySelector('.selected').focus({preventScroll:true});
    });
    </script></html>"""
    Path("ReleaseGuard_Demo.html").write_text(html + script.replace("DATA", json.dumps(pages)),
                                              encoding="utf-8")
