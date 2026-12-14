"""scene_engine.numbers：語意數字抽取，含 BTC/ETH 同句不混的鐵則案例。"""
from media.scene_engine.numbers import extract_numbers, primary_numbers


def _by_label(text):
    return {n.label_zh: n for n in extract_numbers(text)}


def test_btc_eth_same_sentence_not_mixed():
    nums = extract_numbers(
        "比特幣 47,995 美元，24小時漲0.39%，以太幣1,478美元，漲0.98%。")
    assert [(n.kind, n.value, n.asset) for n in nums] == [
        ("price_usd", 47995.0, "BTC"),
        ("percent_change", 0.39, "BTC"),
        ("price_usd", 1478.0, "ETH"),
        ("percent_change", 0.98, "ETH"),
    ]
    assert nums[1].label_zh == "+0.39%"
    assert nums[1].period == "24h"
    assert nums[0].label_zh == "47,995 美元"


def test_signed_percent_adjacent_to_price():
    nums = _by_label("以太幣1,478美元+0.98%")
    assert nums["+0.98%"].asset == "ETH"
    assert nums["1,478 美元"].kind == "price_usd"


def test_amounts_with_multipliers_and_qualifier():
    nums = _by_label("機構買入超過100億美元，淨流入5.709億美元，爆倉4,110萬美元")
    assert nums["超過 100 億美元"].kind == "amount_usd"
    assert nums["超過 100 億美元"].value == 100 * 10**8
    assert nums["超過 100 億美元"].qualifier == "超過"
    assert nums["5.709 億美元"].value == 5.709 * 10**8
    assert nums["4,110 萬美元"].value == 4110 * 10**4


def test_fear_greed_index():
    (n,) = extract_numbers("恐懼貪婪指數只有7，市場極度恐懼")
    assert (n.kind, n.value, n.context_zh) == ("index_value", 7.0, "恐懼貪婪指數")


def test_vote_pair():
    nums = extract_numbers("參議院以82票對14票通過法案")
    assert [(n.kind, n.value) for n in nums] == [("vote", 82.0), ("vote", 14.0)]


def test_coin_count_and_average_price():
    nums = _by_label("塞勒持有85.3萬枚比特幣，均價75,409美元")
    assert nums["85.3 萬枚"].kind == "count"
    assert nums["85.3 萬枚"].value == 853000.0
    assert nums["85.3 萬枚"].asset == "BTC"
    assert nums["75,409 美元"].kind == "price_usd"
    assert nums["75,409 美元"].asset == "BTC"


def test_negative_percent_and_small_price():
    nums = _by_label("Solana跌0.51%，某代幣價格0.7811美元")
    assert nums["-0.51%"].value == -0.51
    assert nums["-0.51%"].asset == "SOL"
    assert nums["0.7811 美元"].kind == "price_usd"
    assert nums["0.7811 美元"].value == 0.7811


def test_volume_percent_not_price_change_subject():
    (n,) = extract_numbers("近30日現貨成交量激增52.65%")
    assert n.kind == "percent_change"
    assert n.subject == "volume"  # 不得被當成價格漲幅


def test_share_percent_is_not_change():
    (n,) = extract_numbers("比特幣市占率達55%")
    assert n.kind == "percent_share"
    assert n.value == 55.0


def test_ambiguous_fenbie_attribution_is_none():
    nums = extract_numbers("比特幣、以太幣分別漲0.39%、0.98%")
    assert [n.asset for n in nums] == [None, None]


def test_unknown_percent_low_confidence_excluded_from_primary():
    text = "回報有12%，比特幣47,995美元"
    unknown = [n for n in extract_numbers(text) if n.subject == "unknown"]
    assert unknown and unknown[0].confidence < 0.6
    assert all(n.subject != "unknown" for n in primary_numbers(text))


def test_no_numbers_no_invention():
    assert extract_numbers("市場氣氛謹慎，投資人觀望中") == []
    assert extract_numbers("") == []


def test_period_nearest_wins():
    nums = extract_numbers("比特幣24小時漲0.39%，以太幣本週漲0.98%")
    assert nums[0].period == "24h"
    assert nums[1].period == "weekly"
