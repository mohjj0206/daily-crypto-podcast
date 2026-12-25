from media.rationality_gate import chart_eligible, strip_duplicate_number
def test_25_vs_50000_rejected():
    s=[{"label":"比特幣價格","value":49975},{"label":"比特幣價格","value":25},{"label":"比特幣價格","value":50000}]
    assert not chart_eligible(s,"candlestick")
def test_unlabeled_rejected():
    assert not chart_eligible([{"label":"","value":1370},{"label":"","value":3250}],"column_compare")
def test_labeled_ok():
    s=[{"label":"12/23 ETH ETF流出","value":1370},{"label":"12/22 ETH ETF流出","value":3250}]
    assert chart_eligible(s,"column_compare")
def test_dup_number_stripped():
    assert strip_duplicate_number("兩家合計關17檔","17")==""
    assert strip_duplicate_number("流出2.941億美元","2.9億")==""
