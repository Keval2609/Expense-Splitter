from typing import Dict, List
from app.schemas.simplify import Transfer
from app.simplify.greedy import simplify_debts_greedy

def simplify_debts_exact(balances: Dict[int, int]) -> List[Transfer]:
    # Filter out zeros
    non_zero = {u: b for u, b in balances.items() if b != 0}
    users = list(non_zero.keys())
    n = len(users)
    
    if n == 0:
        return []
        
    # Precompute subset sums
    mask_sum = [0] * (1 << n)
    for mask in range(1 << n):
        s = 0
        for i in range(n):
            if mask & (1 << i):
                s += non_zero[users[i]]
        mask_sum[mask] = s

    # dp[mask] = (max_zero_subsets, best_prev_mask)
    dp = [(0, 0)] * (1 << n)
    
    for mask in range(1, 1 << n):
        best_val = -1
        best_prev = 0
        
        for i in range(n):
            if mask & (1 << i):
                prev_mask = mask ^ (1 << i)
                if dp[prev_mask][0] > best_val:
                    best_val = dp[prev_mask][0]
                    best_prev = prev_mask
                    
        is_zero = 1 if mask_sum[mask] == 0 else 0
        dp[mask] = (best_val + is_zero, best_prev)
        
    # Reconstruct the independent zero-sum subsets
    curr_mask = (1 << n) - 1
    subsets = []
    current_subset = []
    
    while curr_mask > 0:
        prev_mask = dp[curr_mask][1]
        
        bit = curr_mask ^ prev_mask
        for i in range(n):
            if bit & (1 << i):
                current_subset.append(users[i])
                break
                
        if prev_mask == 0 or mask_sum[prev_mask] == 0:
            subsets.append(current_subset)
            current_subset = []
            
        curr_mask = prev_mask
        
    # Solve each subset independently using the greedy solver
    transfers = []
    for subset_users in subsets:
        subset_balances = {u: non_zero[u] for u in subset_users}
        transfers.extend(simplify_debts_greedy(subset_balances))
        
    return transfers
