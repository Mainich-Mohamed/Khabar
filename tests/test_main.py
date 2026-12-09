from types import SimpleNamespace

from app import main


def result(digest, arabic=None):
    return SimpleNamespace(digest=digest, considered=7, usage=SimpleNamespace(input_tokens=1, output_tokens=2),
                           arabic=arabic)


def test_cmd_update_reports_skipped_update(monkeypatch, capsys):
    monkeypatch.setattr(main, "run_update", lambda s, send: result(None))
    assert main.cmd_update(None) == 0
    assert "No update sent" in capsys.readouterr().out


def test_cmd_preview_update_writes_file_only_when_there_is_an_update(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main, "run_update", lambda s, send: result(None))
    main.cmd_preview_update(None)
    assert not (tmp_path / "preview-update.html").exists()

    digest = SimpleNamespace(html="<p>hi</p>", subject="S")
    monkeypatch.setattr(main, "run_update", lambda s, send: result(digest))
    main.cmd_preview_update(None)
    assert (tmp_path / "preview-update.html").read_text(encoding="utf-8") == "<p>hi</p>"


def test_cmd_preview_update_also_writes_the_arabic_copy(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    english, arabic = SimpleNamespace(html="<p>en</p>", subject="S"), SimpleNamespace(html="<p>ar</p>", subject="ع")
    monkeypatch.setattr(main, "run_update", lambda s, send: result(english, arabic))
    main.cmd_preview_update(None)
    assert (tmp_path / "preview-update-ar.html").read_text(encoding="utf-8") == "<p>ar</p>"
    assert "Subject (ar): ع" in capsys.readouterr().out


def test_cmd_preview_update_says_when_no_arabic_copy_was_built(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main, "run_update", lambda s, send: result(SimpleNamespace(html="<p>en</p>", subject="S")))
    main.cmd_preview_update(None)
    assert not (tmp_path / "preview-update-ar.html").exists()
    assert "No Arabic copy was built" in capsys.readouterr().out


def test_cmd_run_and_update_print_the_arabic_subject_when_sent(monkeypatch, capsys):
    english, arabic = SimpleNamespace(subject="S"), SimpleNamespace(subject="ع")
    monkeypatch.setattr(main, "run_digest", lambda s, send: result(english, arabic))
    monkeypatch.setattr(main, "run_update", lambda s, send: result(english))
    main.cmd_run(None)
    assert "Sent (ar): ع" in capsys.readouterr().out
    main.cmd_update(None)
    assert "(ar)" not in capsys.readouterr().out
