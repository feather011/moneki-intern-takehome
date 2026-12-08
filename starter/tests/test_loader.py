"""文档格式和编号来源遵循公开 API 契约。"""

from datetime import date

from kbqa.loader import load_document, load_knowledge_base


def test_loads_markdown_utf8_gb18030_and_visible_html(tmp_path):
    (tmp_path / "KB-711_制度.md").write_text(
        "---\ndoc_id: KB-711\ntitle: 制度标题\nstatus: 现行\n---\nMarkdown 正文", encoding="utf-8",
    )
    (tmp_path / "KB-712_通知.txt").write_bytes(
        "标题：旧 OA 通知\n自 2026 年 8 月 15 日起执行。𠀀".encode("gb18030"),
    )
    (tmp_path / "KB-713_邮件.TXT").write_text("Subject: Supply Update\nUTF-8 正文", encoding="utf-8")
    (tmp_path / "KB-714_常见问题.HTML").write_text(
        "<html><head><title>营业 FAQ - 门店</title><meta name='test' content='irrelevant'>"
        "</head><body><nav>隐藏导航</nav><style>隐藏样式</style>"
        "<h2>门店开票</h2><p>电子发票 &amp; 抬头</p><script>隐藏脚本</script>"
        "<footer>隐藏页脚</footer></body></html>",
        encoding="utf-8",
    )
    docs, warnings = load_knowledge_base(tmp_path)
    by_id = {doc.doc_id: doc for doc in docs}
    assert sorted(by_id) == ["KB-711", "KB-712", "KB-713", "KB-714"]
    assert by_id["KB-711"].text == "Markdown 正文"
    assert by_id["KB-712"].title == "旧 OA 通知"
    assert by_id["KB-712"].effective_from == date(2026, 8, 15)
    assert "𠀀" in by_id["KB-712"].text
    assert by_id["KB-713"].title == "Supply Update"
    assert "UTF-8 正文" in by_id["KB-713"].text
    assert by_id["KB-714"].title == "营业 FAQ"
    assert by_id["KB-714"].text == "门店开票\n电子发票 & 抬头"
    assert not warnings


def test_filename_is_authoritative_and_unnumbered_file_excluded(tmp_path):
    named = tmp_path / "KB-720_文件.md"
    numbered_content = "---\ndoc_id: KB-999\ntitle: 文档\n---\n真实正文"
    named.write_text(numbered_content, encoding="utf-8")
    unnumbered = tmp_path / "README.md"
    unnumbered.write_text(numbered_content, encoding="utf-8")
    (tmp_path / "KB-721_不支持.csv").write_text("忽略这一项", encoding="utf-8")

    docs, warnings = load_knowledge_base(tmp_path)

    assert [(doc.doc_id, doc.text) for doc in docs] == [("KB-720", "真实正文")]
    assert load_document(unnumbered) is None
    assert any("KB-999" in warning and "KB-720" in warning for warning in warnings)
    assert any("README.md" in warning for warning in warnings)
