class Calculator:
    precision: int = 2
    def add(self, a: float, b: float) -> float:
        return round(a + b, self.precision)
    def divide(self, a: float, b: float) -> float:
        return a / b