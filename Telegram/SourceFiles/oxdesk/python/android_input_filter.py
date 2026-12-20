class InputFilter:
    _java_name = "android.text.InputFilter"

    class LengthFilter:
        _java_name = "android.text.InputFilter$LengthFilter"

        def __init__(self, maximum):
            self.maximum = max(0, int(maximum))

        def getMax(self):
            return self.maximum

        def filter(self, source, start, end, dest, dstart, dend):
            def units(value):
                return str(value).encode("utf-16-le", "surrogatepass")

            source = units(source)[2 * start:2 * end]
            remaining = self.maximum - (len(units(dest)) // 2 - (dend - dstart))
            if remaining <= 0:
                return "" if source else None
            if len(source) // 2 <= remaining:
                return None
            result = source[:2 * remaining].decode("utf-16-le", "surrogatepass")
            return result[:-1] if result and 0xD800 <= ord(result[-1]) <= 0xDBFF else result
