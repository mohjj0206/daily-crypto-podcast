from scripts.performance_reality_gate import check
def test_ok(): assert check({"performance_source":"a","reality_source":"b","absurd_quantified":{"value":"50%","source":"s"},"comments":[{"masked":True,"source":"s"}]})==[]
def test_bad(): assert check({"comments":[{"masked":False}]})
if __name__=="__main__": test_ok(); test_bad(); print("2 passed")
