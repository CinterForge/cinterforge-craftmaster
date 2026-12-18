// Transport adapter for the existing shared CraftMaster recognition and geometry engines.
// Only the owning local Server supplies file paths; the WebView supplies scan data.
#include "CraftMaster/Core/CinterForgeCardRecognitionIndex.h"
#include "CraftMaster/Assets/CraftMasterImageProcessing.h"
#include "CraftMaster/FormatSupport/rapidjson/include/rapidjson/document.h"
#include "CraftMaster/FormatSupport/rapidjson/include/rapidjson/writer.h"
#include "CraftMaster/FormatSupport/rapidjson/include/rapidjson/stringbuffer.h"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iostream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <vector>

namespace {
using rapidjson::Value;
using Writer = rapidjson::Writer<rapidjson::StringBuffer>;
std::string stringField(const Value& obj, const char* key) {
    if (!obj.HasMember(key) || !obj[key].IsString()) throw std::runtime_error(std::string("Missing string: ") + key);
    return obj[key].GetString();
}
int intField(const Value& obj, const char* key) {
    if (!obj.HasMember(key) || !obj[key].IsInt()) throw std::runtime_error(std::string("Missing integer: ") + key);
    return obj[key].GetInt();
}
void text(Writer& w, const char* key, const std::string& value) { w.Key(key); w.String(value.c_str(), static_cast<rapidjson::SizeType>(value.size())); }
void quad(Writer& w, const char* key, const float* values) {
    w.Key(key); w.StartArray(); for (int i=0;i<8;++i) w.Double(values[i]); w.EndArray();
}
void recognize(const Value& req, Writer& w) {
    CinterForgeCardImageSignature sig;
    if (req.HasMember("image_signature") && req["image_signature"].IsObject()) {
        const auto& s=req["image_signature"];
        if (s.HasMember("ahash") && s["ahash"].IsString()) sig.ahash=s["ahash"].GetString();
        if (s.HasMember("dhash") && s["dhash"].IsString()) sig.dhash=s["dhash"].GetString();
        if (s.HasMember("avg_rgb") && s["avg_rgb"].IsArray())
            for (const auto& v:s["avg_rgb"].GetArray()) if (v.IsNumber() && sig.avgRGB.size()<3) sig.avgRGB.push_back(v.GetDouble());
    }
    auto result=CinterForgeCardRecognitionIndex::Shared().RecognizeFiles(stringField(req,"publisher"),
        stringField(req,"registry_csv"),stringField(req,"signature_file"),stringField(req,"ocr_text"),
        std::clamp(intField(req,"limit"),1,50),sig.valid()?&sig:nullptr);
    if (!result.ok) throw std::runtime_error(result.error);
    w.Key("ok"); w.Bool(true); text(w,"publisher",result.publisher);
    w.Key("candidates"); w.StartArray();
    for (const auto& c:result.candidates) {
        w.StartObject(); text(w,"uci",c.uci); text(w,"name",c.name); text(w,"set_name",c.setName);
        text(w,"set_code",c.setCode); text(w,"year",c.year); text(w,"collector_number",c.collectorNumber);
        w.Key("score"); w.Double(c.score); text(w,"reason",c.reason); w.EndObject();
    }
    w.EndArray();
}
void normalize(const Value& req, Writer& w) {
    int width=intField(req,"width"),height=intField(req,"height");
    if (width<64 || height<64 || width>4096 || height>4096) throw std::runtime_error("Invalid image dimensions");
    const auto bytes=static_cast<std::size_t>(width)*height*4;
    std::ifstream input(stringField(req,"input_file"),std::ios::binary|std::ios::ate);
    if (!input || input.tellg()!=static_cast<std::streamoff>(bytes)) throw std::runtime_error("Invalid cached RGBA size");
    input.seekg(0); std::vector<unsigned char> pixels(bytes);
    if (!input.read(reinterpret_cast<char*>(pixels.data()),bytes)) throw std::runtime_error("RGBA read failed");
    std::vector<MCTextObservation> observations;
    if (req.HasMember("text") && req["text"].IsArray()) for(const auto& row:req["text"].GetArray()) {
        if (!row.IsArray() || row.Size()!=5) throw std::runtime_error("Invalid OCR observation");
        for (const auto& v:row.GetArray()) if (!v.IsNumber() || !std::isfinite(v.GetDouble()) || v.GetDouble()<0 || v.GetDouble()>1) throw std::runtime_error("Invalid OCR coordinate");
        observations.push_back({row[0].GetFloat(),row[1].GetFloat(),row[2].GetFloat(),row[3].GetFloat(),row[4].GetFloat()});
    }
    if(observations.size()<2) throw std::runtime_error("At least two OCR observations required");
    MCCardNormalizeHints hints{}; hints.textObservations=observations.data(); hints.textObservationCount=static_cast<int>(observations.size()); hints.expectedWidthToHeight=2.5f/3.5f;
    MCCardNormalizeOptions opts{}; opts.edgeSearchFraction=.04f; opts.refineEdges=1; opts.perspectiveCorrect=1;
    // Same Desktop policy as the existing message handler: no inferred residual deskew without OCR baselines.
    opts.residualDeskew=0; opts.cleanEdges=1; opts.trim=1; opts.enhance=0;
    unsigned char* raw=nullptr; int outWidth=0,outHeight=0,rowBytes=0; MCCardNormalizeDiagnostics diag{};
    int status=MCNormalizeCardWithHintsRGBA8(pixels.data(),width,height,width*4,&hints,&opts,&raw,&outWidth,&outHeight,&rowBytes,&diag);
    std::unique_ptr<unsigned char,decltype(&MCFreeImagePixels)> result(raw,MCFreeImagePixels);
    if(status || !raw || outWidth<=0 || outHeight<=0 || rowBytes<outWidth*4) throw std::runtime_error("Shared native normalization failed: "+std::to_string(status));
    std::ofstream output(stringField(req,"output_file"),std::ios::binary);
    for(int y=0;y<outHeight;++y) output.write(reinterpret_cast<const char*>(raw+y*static_cast<std::size_t>(rowBytes)),outWidth*4);
    output.close(); if(!output) throw std::runtime_error("Normalized RGBA write failed");
    w.Key("ok"); w.Bool(true); w.Key("width"); w.Int(outWidth); w.Key("height"); w.Int(outHeight);
    w.Key("confidence"); w.Double(diag.confidence); w.Key("residual_deskew"); w.Double(diag.residualRotationDegrees);
    quad(w,"rough_quad",diag.roughQuadXY); quad(w,"refined_quad",diag.refinedQuadXY);
}
}
int CraftMasterIdentifireCLI(int argc,char** argv) {
    if(argc!=4) { std::cerr<<"Usage: identifire REQUEST.json RESULT.json\n"; return 2; }
    try {
        std::ifstream input(argv[2]); if(!input) throw std::runtime_error("Cannot open Identifire request");
        std::ostringstream bytes; bytes<<input.rdbuf(); rapidjson::Document req; req.Parse(bytes.str().c_str());
        if(req.HasParseError() || !req.IsObject()) throw std::runtime_error("Invalid Identifire request JSON");
        rapidjson::StringBuffer buffer; Writer w(buffer); w.StartObject();
        const auto op=stringField(req,"operation");
        if(op=="recognize") recognize(req,w); else if(op=="normalize") normalize(req,w); else throw std::runtime_error("Unknown Identifire operation");
        w.EndObject(); std::ofstream output(argv[3]); output<<buffer.GetString(); output.close();
        if(!output) throw std::runtime_error("Cannot write Identifire result");
        return 0;
    } catch(const std::exception& e) { std::cerr<<"Identifire: "<<e.what()<<'\n'; return 1; }
}
