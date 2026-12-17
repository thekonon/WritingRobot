import pytest

from src.datamatrix.create_c_file import DEFAULT_OUTPUT, KMatrix, main

HEADER = (
    "Message name,Signal Name,ID,Unit,Length [bits],Start Bit,Value Range,Initial Value,From,Description\n"
)


def test_repository_csv_is_valid():
    matrix = KMatrix()
    assert len(matrix.signals) == 18


def test_export_is_up_to_date(tmp_path):
    """data.c in the repo must match what the generator produces from the CSV."""
    output = tmp_path / "data.c"
    KMatrix().export_data(output)
    from src.datamatrix.create_c_file import DEFAULT_OUTPUT

    assert output.read_text() == DEFAULT_OUTPUT.read_text(), "run: python src/datamatrix/create_c_file.py"


def test_blank_lines_are_skipped(tmp_path):
    path = tmp_path / "blank.csv"
    path.write_text(HEADER + "Ok,Sig,10,/,3,0,7,0,X,fine\n,,,,,,,,,\n\nOk,Sig2,10,/,3,3,7,0,X,fine\n")
    assert [s.signal_name for s in KMatrix(path).signals] == ["Sig", "Sig2"]


def test_main_writes_data_c(tmp_path, capsys):
    output = tmp_path / "data.c"
    main(output)
    assert output.read_text() == DEFAULT_OUTPUT.read_text()
    assert "Wrote 18 signals" in capsys.readouterr().out


@pytest.mark.parametrize(
    "row, message",
    [
        ("A,B,10,/,65,0,16384,0,X,too long", "length"),
        ("A,B,10,/,32,40,100,0,X,past end of frame", "do not fit"),
        ("A,B,10,/,3,0,8,0,X,max above 2^n-1", "value range"),
        ("A,B,10,/,3,0,7,8,X,init outside range", "initial value"),
        ("A,B,2048,/,3,0,7,0,X,extended id", "11-bit"),
        ("A,B,10,/,3,0,7,0,X", "columns"),
        ("A,B,ten,/,3,0,7,0,X,not a number", "invalid literal"),
    ],
)
def test_bad_rows_raise_with_line_number(tmp_path, row, message):
    path = tmp_path / "bad.csv"
    path.write_text(HEADER + "Ok,Sig,10,/,3,0,7,0,X,fine\n" + row + "\n")
    with pytest.raises(ValueError, match=rf"bad\.csv:3: .*{message}"):
        KMatrix(path)
