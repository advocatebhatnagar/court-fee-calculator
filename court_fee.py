#!/usr/bin/env python3
"""
Court Fee & Stamp Duty Calculator — computes court fee for civil suits/appeals/executions
by suit value and matter type. State rules in YAML (MVP: Delhi).
"""
import sys, argparse, json
from pathlib import Path

try:
    import yaml
except ImportError:
    print("Error: pyyaml not installed. Run: pip install pyyaml", file=sys.stderr)
    sys.exit(1)

# ------- Default state rules (MVP: Delhi) -------
DEFAULT_RULES = """
states:
  delhi:
    name: "Delhi"
    currency: "INR"
    court_fee:
      - name: "Civil Suit (Money)"
        schedule: "I"
        article: "1"
        description: "Plaintiff in a suit for money"
        # Slabs: up_to, rate_per_100, base_fee (for amounts above previous slab)
        slabs:
          - up_to: 50000
            rate_per_100: 7
            base_fee: 0
          - up_to: 100000
            rate_per_100: 7
            base_fee: 3500
          - up_to: 500000
            rate_per_100: 6
            base_fee: 7000
          - up_to: 1000000
            rate_per_100: 5
            base_fee: 31000
          - up_to: 5000000
            rate_per_100: 4
            base_fee: 81000
          - up_to: 10000000
            rate_per_100: 3.5
            base_fee: 241000
          - up_to: null  # no upper limit
            rate_per_100: 3
            base_fee: 416000

      - name: "Appeal from Decree"
        schedule: "II"
        article: "1"
        description: "Appeal from original decree"
        # Fixed percentage of suit value
        percentage: 0.5  # 50% of original suit court fee

      - name: "Execution Application (Money)"
        schedule: "I"
        article: "28"
        description: "Execution of decree for money"
        percentage: 0.5  # 50% of original court fee

    stamp_duty:
      - name: "Agreement/Contract"
        description: "Stamp duty on agreements"
        rate_percent: 0.1  # 0.1% of value
        max_cap: 10000
      - name: "Power of Attorney"
        description: "General Power of Attorney"
        fixed: 1000
      - name: "Affidavit"
        description: "Affidavit stamp paper"
        fixed: 100
"""

def load_rules(path=None):
    if path and Path(path).exists():
        with open(path) as f:
            return yaml.safe_load(f)
    return yaml.safe_load(DEFAULT_RULES)

def calc_court_fee(suit_value, rule):
    """Calculate court fee from slab rules."""
    slabs = rule.get('slabs', [])
    if not slabs:
        return None
    
    remaining = suit_value
    total_fee = 0
    prev_upper = 0
    
    for slab in slabs:
        upper = slab.get('up_to')
        rate = slab['rate_per_100']
        base = slab.get('base_fee', 0)
        
        if upper is None:
            # Last slab - apply rate to remaining
            if remaining > prev_upper:
                total_fee += ((remaining - prev_upper) / 100) * rate
            break
        
        if remaining > upper:
            # Full slab
            slab_amt = upper - prev_upper
            total_fee += (slab_amt / 100) * rate
        else:
            # Partial slab
            if remaining > prev_upper:
                total_fee += ((remaining - prev_upper) / 100) * rate
            break
        prev_upper = upper
    
    # If there was a base_fee in last slab, use that logic
    # Actually the slabs above work as progressive rates
    # The base_fee approach is alternative - let's use the rate-based approach
    
    return round(total_fee, 2)

def calc_fee_simple(value, percentage):
    return round(value * percentage, 2)

def calc_stamp_duty(value, rule):
    if 'rate_percent' in rule:
        fee = value * rule['rate_percent'] / 100
        if 'max_cap' in rule:
            fee = min(fee, rule['max_cap'])
        return round(fee, 2)
    if 'fixed' in rule:
        return rule['fixed']
    return None

def main():
    ap = argparse.ArgumentParser(
        description="Court Fee & Stamp Duty Calculator — state rules in YAML",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --value 500000 --type suit --state delhi
  %(prog)s --value 500000 --type appeal --state delhi
  %(prog)s --value 1000000 --type stamp --stamp-type agreement --state delhi
  %(prog)s --rules my_rules.yaml --value 250000 --type suit --state maharashtra
        """
    )
    ap.add_argument("--value", "-v", type=float, required=True, help="Suit/transaction value")
    ap.add_argument("--type", "-t", choices=["suit", "appeal", "execution", "stamp"], required=True)
    ap.add_argument("--state", "-s", default="delhi", help="State key (default: delhi)")
    ap.add_argument("--stamp-type", help="Stamp duty type (for --type stamp)")
    ap.add_argument("--rules", "-r", help="Custom YAML rules file")
    ap.add_argument("--json", action="store_true", help="Output JSON")
    args = ap.parse_args()

    rules = load_rules(args.rules)
    state_key = args.state.lower()
    if state_key not in rules['states']:
        print(f"Error: State '{state_key}' not in rules. Available: {list(rules['states'].keys())}", file=sys.stderr)
        sys.exit(1)
    
    state = rules['states'][state_key]
    cf_rules = state.get('court_fee', [])
    sd_rules = state.get('stamp_duty', [])

    result = {
        "state": state['name'],
        "value": args.value,
        "type": args.type,
        "currency": state.get('currency', 'INR')
    }

    if args.type == "suit":
        rule = next((r for r in cf_rules if "Suit" in r['name']), None)
        if rule:
            fee = calc_court_fee(args.value, rule)
            result["court_fee"] = fee
            result["details"] = rule
    elif args.type == "appeal":
        rule = next((r for r in cf_rules if "Appeal" in r['name']), None)
        if rule:
            suit_fee = calc_court_fee(args.value, rule) if 'slabs' in rule else None
            if suit_fee is None and 'percentage' in rule:
                suit_fee = calc_fee_simple(args.value, rule['percentage'])
            result["court_fee"] = suit_fee
            result["details"] = rule
    elif args.type == "execution":
        rule = next((r for r in cf_rules if "Execution" in r['name']), None)
        if rule:
            suit_fee = calc_court_fee(args.value, rule) if 'slabs' in rule else None
            if suit_fee is None and 'percentage' in rule:
                suit_fee = calc_fee_simple(args.value, rule['percentage'])
            result["court_fee"] = suit_fee
            result["details"] = rule
    elif args.type == "stamp":
        if not args.stamp_type:
            print("Error: --stamp-type required for stamp duty", file=sys.stderr)
            sys.exit(1)
        rule = next((r for r in sd_rules if args.stamp_type.lower() in r['name'].lower()), None)
        if rule:
            fee = calc_stamp_duty(args.value, rule)
            result["stamp_duty"] = fee
            result["details"] = rule
        else:
            print(f"Error: Stamp type '{args.stamp_type}' not found. Available: {[r['name'] for r in sd_rules]}", file=sys.stderr)
            sys.exit(1)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"State: {result['state']}")
        print(f"Value: {result['currency']} {args.value:,.2f}")
        print(f"Type: {args.type}")
        if 'court_fee' in result:
            print(f"Court Fee: {result['currency']} {result['court_fee']:,.2f}")
        if 'stamp_duty' in result:
            print(f"Stamp Duty: {result['currency']} {result['stamp_duty']:,.2f}")

if __name__ == "__main__":
    main()