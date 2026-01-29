from __future__ import annotations

import argparse
import json
from typing import List

from core.formatter import write_output
from core.models import ReconciliationContext, load_po_db, load_rules
from core.orchestrator import Orchestrator


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Multi-agent invoice reconciliation system")
    parser.add_argument("--po-db", type=str, required=True, help="Path to PO database JSON")
    parser.add_argument("--invoices-dir", type=str, required=True, help="Directory with invoice files")
    parser.add_argument("--rules", type=str, default="", help="Rules JSON file")
    parser.add_argument("--output", type=str, required=True, help="Output JSON path")
    parser.add_argument("--limit", type=int, default=None, help="Max number of invoices to process")
    return parser.parse_args()


def print_summary(results: List[ReconciliationContext]) -> None:
    if not results:
        print("No invoices processed.")
        return

    # Interactive header
    print("\n" + "="*80)
    print("🚀 MULTI-AGENT INVOICE RECONCILIATION SYSTEM 🚀".center(80))
    print("="*80)
    
    # Summary stats
    total = len(results)
    approved = sum(1 for r in results if r.resolution == "auto_approve")
    review = sum(1 for r in results if r.resolution == "review")
    escalate = sum(1 for r in results if r.resolution == "escalate")
    
    print(f"\n📊 SUMMARY STATISTICS:")
    print(f"   Total Invoices Processed: {total}")
    print(f"   ✅ Auto-Approved: {approved} ({approved/total*100:.1f}%)")
    print(f"   🔍 Needs Review: {review} ({review/total*100:.1f}%)")
    print(f"   ⚠️  Escalated: {escalate} ({escalate/total*100:.1f}%)")
    
    # Detailed table
    print(f"\n📋 DETAILED RESULTS:")
    header = f"{'Invoice':40} {'PO':10} {'Resolution':12} {'ResConf':7} {'DocConf':7} {'MatchConf':9}"
    print(header)
    print("-" * len(header))

    for ctx in results:
        invoice_name = ctx.invoice_path.split("\\")[-1][:40]
        po_number = ctx.matched_po.po_number if ctx.matched_po else "-"
        resolution = ctx.resolution or "-"
        
        # Add emoji for resolution
        res_emoji = ""
        if resolution == "auto_approve":
            res_emoji = "✅ "
        elif resolution == "review":
            res_emoji = "🔍 "
        elif resolution == "escalate":
            res_emoji = "⚠️ "
        
        res_conf = f"{ctx.resolution_confidence:.2f}" if ctx.resolution_confidence else "-"
        doc_conf = f"{ctx.document_confidence:.2f}" if ctx.document_confidence else "-"
        match_conf = f"{ctx.po_match_confidence:.2f}" if ctx.po_match_confidence else "-"
        
        print(f"{invoice_name:40} {po_number:10} {res_emoji + resolution:12} {res_conf:7} {doc_conf:7} {match_conf:9}")
    
    print("\n" + "="*80)


def main() -> None:
    args = parse_args()
    
    # Interactive startup
    print("🚀 Starting Multi-Agent Invoice Reconciliation System...")
    print(f"📁 Loading PO database from: {args.po_db}")
    print(f"📂 Scanning invoices in: {args.invoices_dir}")
    print(f"⚖️  Using rules: {args.rules if args.rules else 'default'}")
    
    po_db = load_po_db(args.po_db)
    rules = load_rules(args.rules)
    
    print(f"✅ Loaded {len(po_db.purchase_orders)} purchase orders")
    
    orchestrator = Orchestrator(rules=rules, po_db=po_db)
    results = orchestrator.reconcile_directory(args.invoices_dir, limit=args.limit)

    print_summary(results)
    write_output(results, args.output)
    
    # Interactive completion
    print(f"\n💾 Results saved to: {args.output}")
    
    # Show first result details if available
    if results:
        print(f"\n🔍 SAMPLE RESULT (First Invoice):")
        ctx = results[0]
        print(f"   File: {ctx.invoice_path}")
        print(f"   Document Confidence: {ctx.document_confidence:.2f}")
        print(f"   Matched PO: {ctx.matched_po.po_number if ctx.matched_po else 'None'}")
        print(f"   Resolution: {ctx.resolution or 'None'}")
        print(f"   Resolution Confidence: {ctx.resolution_confidence:.2f if ctx.resolution_confidence else 0:.2f}")
        
        # Show discrepancies if any
        if ctx.discrepancies:
            print(f"   Discrepancies Found: {len(ctx.discrepancies)}")
            for i, disc in enumerate(ctx.discrepancies[:3], 1):  # Show max 3
                print(f"     {i}. {disc.field}: {disc.invoice_value} vs {disc.po_value} ({disc.severity})")
    
    print("\n🎉 Processing complete!")


if __name__ == "__main__":
    main()
