"""
Receipt Scanner & Enhancer (High-Precision Document Scan Pipeline)
Preserves 100% original text, signatures, and stamps without distortion or AI hallucinations.
"""
import os
import sys
import argparse
import glob
import cv2
import numpy as np
from PIL import Image

def process_single_receipt(img_path, out_path=None, white_level=218.0, black_level=35.0, margin=40, custom_crop=None):
    img = cv2.imread(img_path)
    if img is None:
        print(f"Error: cannot read image from {img_path}")
        return None
        
    h, w = img.shape[:2]
    
    if custom_crop is not None:
        y1, y2, x1, x2 = custom_crop
        crop = img[y1:y2, x1:x2]
    else:
        # Auto-detect text/receipt area via local standard deviation
        scale_det = 800.0 / max(h, w)
        sw, sh = int(w * scale_det), int(h * scale_det)
        small = cv2.resize(img, (sw, sh))
        gray_small = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        
        blur = cv2.GaussianBlur(gray_small.astype(np.float32), (15, 15), 0)
        blur_sq = cv2.GaussianBlur((gray_small.astype(np.float32))**2, (15, 15), 0)
        std = np.sqrt(np.maximum(0, blur_sq - blur**2))
        
        text_mask = (std > 11).astype(np.uint8) * 255
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 45))
        closed = cv2.morphologyEx(text_mask, cv2.MORPH_CLOSE, kernel)
        
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if contours:
            largest = max(contours, key=cv2.contourArea)
            bx, by, bw, bh = cv2.boundingRect(largest)
            pad_x = int(bw * 0.08 / scale_det)
            pad_y = int(bh * 0.04 / scale_det)
            x1 = max(0, int(bx / scale_det) - pad_x)
            x2 = min(w, int((bx + bw) / scale_det) + pad_x)
            y1 = max(0, int(by / scale_det) - pad_y)
            y2 = min(h, int((by + bh) / scale_det) + pad_y)
        else:
            x1, y1, x2, y2 = 0, 0, w, h
        crop = img[y1:y2, x1:x2]

    ch, cw = crop.shape[:2]
    
    # 2. Local background illumination estimation (Shadow removal)
    scale_bg = 600.0 / cw
    bg_w, bg_h = 600, int(ch * scale_bg)
    crop_small = cv2.resize(crop, (bg_w, bg_h))
    crop_small_gray = cv2.cvtColor(crop_small, cv2.COLOR_BGR2GRAY)
    
    local_mean = cv2.blur(crop_small_gray, (25, 25))
    ink_mask = (crop_small_gray < (local_mean - 10)).astype(np.uint8) * 255
    ink_dil = cv2.dilate(ink_mask, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)))
    
    bg_clean = cv2.inpaint(crop_small, ink_dil, 5, cv2.INPAINT_TELEA)
    bg_smooth = cv2.GaussianBlur(bg_clean.astype(np.float32), (25, 25), 0)
    bg_full = cv2.resize(bg_smooth, (cw, ch), interpolation=cv2.INTER_CUBIC)
    bg_full = np.maximum(bg_full, 10.0)
    
    # Division normalization
    flat = (crop.astype(np.float32) / bg_full) * 242.0
    flat = np.clip(flat, 0, 255).astype(np.uint8)
    
    # Color-preserving level stretch in Lab space
    lab = cv2.cvtColor(flat, cv2.COLOR_BGR2LAB)
    L, A, B = cv2.split(lab)
    L_f = L.astype(np.float32)
    L_stretched = np.clip((L_f - black_level) / (white_level - black_level) * 255.0, 0, 255).astype(np.uint8)
    res = cv2.cvtColor(cv2.merge([L_stretched, A, B]), cv2.COLOR_LAB2BGR)
    
    if margin > 0:
        res = cv2.copyMakeBorder(res, margin, margin, margin, margin, cv2.BORDER_CONSTANT, value=[255, 255, 255])
        
    if out_path:
        ext = os.path.splitext(out_path)[1].lower()
        if ext in ['.png']:
            cv2.imwrite(out_path, res, [cv2.IMWRITE_PNG_COMPRESSION, 4])
        else:
            cv2.imwrite(out_path, res, [cv2.IMWRITE_JPEG_QUALITY, 95])
        print(f"Saved: {out_path} ({res.shape[1]}x{res.shape[0]})")
        
    return res

def create_a4_pdf(image_paths, output_pdf_path):
    import fitz # PyMuPDF
    doc = fitz.open()
    a4_w, a4_h = 595.3, 841.9
    margin = 36.0
    target_rect = fitz.Rect(margin, margin, a4_w - margin, a4_h - margin)
    
    for p in image_paths:
        page = doc.new_page(width=a4_w, height=a4_h)
        page.insert_image(target_rect, filename=p, keep_proportion=True)
        
    doc.save(output_pdf_path)
    print(f"Saved PDF: {output_pdf_path} ({len(doc)} pages)")

def create_combined_a4_png(image_paths, output_sheet_path):
    a4_sheet = Image.new('RGB', (2480, 3508), (255, 255, 255))
    n = len(image_paths)
    
    if n <= 4:
        cell_w, cell_h = 1140, 1650
        positions = [(70, 70), (1270, 70), (70, 1780), (1270, 1780)]
    else:
        # Default 2x2 grid for up to 4
        cell_w, cell_h = 1140, 1650
        positions = [(70, 70), (1270, 70), (70, 1780), (1270, 1780)]
        
    for idx, p in enumerate(image_paths[:4]):
        img = Image.open(p)
        iw, ih = img.size
        scale = min(cell_w / iw, cell_h / ih)
        nw, nh = int(iw * scale), int(ih * scale)
        resized = img.resize((nw, nh), Image.LANCZOS)
        
        px, py = positions[idx]
        offset_x = px + (cell_w - nw) // 2
        offset_y = py + (cell_h - nh) // 2
        a4_sheet.paste(resized, (offset_x, offset_y))
        
    a4_sheet.save(output_sheet_path, format="PNG", compress_level=4)
    print(f"Saved Consolidated A4 PNG: {output_sheet_path}")

def main():
    parser = argparse.ArgumentParser(description="High-Speed Document Scanner for Receipts")
    parser.add_argument("inputs", nargs="+", help="Input image file path(s) or glob pattern")
    parser.add_argument("--outdir", default=None, help="Output directory")
    parser.add_argument("--format", choices=["png", "jpg"], default="png", help="Output format (png/jpg)")
    parser.add_argument("--pdf", action="store_true", help="Generate combined PDF")
    parser.add_argument("--sheet", action="store_true", help="Generate 4-in-1 consolidated A4 PNG sheet")
    
    args = parser.parse_args()
    
    # Resolve all files
    files = []
    for item in args.inputs:
        matched = glob.glob(item)
        if matched:
            files.extend(matched)
        else:
            files.append(item)
            
    if not files:
        print("No files found to process.")
        return
        
    out_files = []
    for f in files:
        if not os.path.exists(f):
            continue
        base = os.path.splitext(os.path.basename(f))[0]
        out_dir = args.outdir if args.outdir else os.path.dirname(f)
        out_name = os.path.join(out_dir, f"{base}_scan.{args.format}")
        res = process_single_receipt(f, out_path=out_name)
        if res is not None:
            out_files.append(out_name)
            
    if args.pdf and out_files:
        pdf_out = os.path.join(args.outdir if args.outdir else os.path.dirname(files[0]), "영수증_스캔본_모음.pdf")
        create_a4_pdf(out_files, pdf_out)
        
    if args.sheet and out_files:
        sheet_out = os.path.join(args.outdir if args.outdir else os.path.dirname(files[0]), "영수증_4종_통합부착지_A4.png")
        create_combined_a4_png(out_files, sheet_out)

if __name__ == "__main__":
    main()
