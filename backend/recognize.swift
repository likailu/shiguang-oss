import AppKit
import PDFKit
import Vision

// Child process: the PDF/image bytes never appear in argv. No HTTP or API credentials here.
let args = CommandLine.arguments
func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data(message.utf8))
    exit(1)
}
guard args.count == 4, let number = Int(args[3]) else { fail("invalid arguments") }
let path = URL(fileURLWithPath: args[2])
let image: CGImage
if number > 0 {
    guard let pdf = PDFDocument(url:path), let page = pdf.page(at:number-1) else { fail("invalid page") }
    let rect = page.bounds(for:.cropBox)
    let size = max(rect.width,rect.height)
    guard size.isFinite, size > 0 else { fail("invalid size") }
    let scale = min(3,2400/size)
    let bitmap = page.thumbnail(of:NSSize(width:rect.width*scale,height:rect.height*scale),for:.cropBox)
    guard let cg=bitmap.cgImage(forProposedRect:nil,context:nil,hints:nil) else { fail("render error") }
    image=cg
} else {
    let options: [CFString:Any] = [kCGImageSourceCreateThumbnailFromImageAlways:true,
        kCGImageSourceCreateThumbnailWithTransform:true,kCGImageSourceThumbnailMaxPixelSize:2800]
    guard let source = CGImageSourceCreateWithURL(path as CFURL,nil),
        let cg = CGImageSourceCreateThumbnailAtIndex(source,0,options as CFDictionary) else { fail("invalid image") }
    image=cg
}
if args[1] == "render" {
    let rep=NSBitmapImageRep(cgImage:image)
    guard let data=rep.representation(using:.jpeg,properties:[.compressionFactor:0.94]) else {fail("jpeg")}
    FileHandle.standardOutput.write(data)
} else {
    let request=VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["zh-Hans","en-US"]
    request.usesLanguageCorrection = false
    do {
        try VNImageRequestHandler(cgImage:image,options:[:]).perform([request])
        print((request.results ?? []).compactMap { $0.topCandidates(1).first?.string }.joined(separator:"\n"))
    } catch { fail("vision unavailable") }
}
