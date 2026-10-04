from app.simplify.greedy import simplify_debts_greedy
from app.simplify.exact import simplify_debts_exact

def test_exact_beats_greedy():
    # Balances: A(+4), B(+3), C(+2), D(-4), E(-5)
    # Exact:
    # Subset 1: A(+4), D(-4) -> 1 transfer
    # Subset 2: B(+3), C(+2), E(-5) -> 2 transfers
    # Total = 3 transfers
    
    # Greedy:
    # 1. min(4, 5) -> 4 from E to A. Balances: E(-1), B(+3), C(+2), D(-4)
    # 2. min(3, 4) -> 3 from D to B. Balances: E(-1), C(+2), D(-1)
    # 3. min(2, 1) -> 1 from D to C. Balances: E(-1), C(+1)
    # 4. min(1, 1) -> 1 from E to C. Balances: 0
    # Total = 4 transfers
    
    balances = {
        1: 4,
        2: 3,
        3: 2,
        4: -4,
        5: -5
    }
    
    greedy_transfers = simplify_debts_greedy(balances)
    exact_transfers = simplify_debts_exact(balances)
    
    assert len(greedy_transfers) == 4
    assert len(exact_transfers) == 3
