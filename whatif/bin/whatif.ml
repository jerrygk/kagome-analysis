(* whatif: change an assumption of the analysis and see what follows from it.

   whatif TABLE.csv                         print every output
   whatif TABLE.csv --json                  the same as one line of JSON, for the tests
   whatif TABLE.csv --set span=400 ...      change inputs, then print
   whatif TABLE.csv --demo                  change one input at a time and show what recomputed

   Inputs: span (°C), effect (b), scatter (decades), n, low, high, levels (the design),
   size_rule (largest|smallest), drop_flagged (true|false). *)

open Kgr_whatif

let set (g : Model.graph) assignment =
  match String.split_on_char '=' assignment with
  | [ "span"; v ] -> Model.Incr.Var.set g.span (float_of_string v)
  | [ "effect"; v ] -> Model.Incr.Var.set g.slope (float_of_string v)
  | [ "scatter"; v ] -> Model.Incr.Var.set g.scatter (float_of_string v)
  | [ ("n" | "low" | "high" | "levels") as k; v ] ->
    let d = Model.Incr.Var.value g.design in
    Model.Incr.Var.set g.design
      (match k with
       | "n" -> { d with n = int_of_string v } | "low" -> { d with low = float_of_string v }
       | "high" -> { d with high = float_of_string v } | _ -> { d with levels = int_of_string v })
  | [ "size_rule"; v ] ->
    let f = Model.Incr.Var.value g.filter in
    Model.Incr.Var.set g.filter { f with size_rule = (if v = "smallest" then Model.Smallest else Model.Largest) }
  | [ "drop_flagged"; v ] ->
    let f = Model.Incr.Var.value g.filter in
    Model.Incr.Var.set g.filter { f with drop_flagged = bool_of_string v }
  | _ -> failwith ("cannot read --set " ^ assignment)

let names = [ "n_primary"; "rho"; "p_exact"; "p_floor"; "b"; "b_lo"; "b_hi"; "furnace_days"; "design_floor"; "power" ]
let nodes = [ "primary"; "rho"; "p_exact"; "floor"; "exponent"; "design_rates"; "furnace_days"; "design_floor"; "power" ]

let print_plain g =
  List.iter (fun n -> Printf.printf "%-13s %.6g\n" n (Model.value g n)) names

let print_json g =
  print_string "{";
  print_string (String.concat ", " (List.map (fun n -> Printf.sprintf "\"%s\": %.10g" n (Model.value g n)) names));
  print_endline "}"

let recomputed g =
  String.concat ", " (List.filter_map (fun n -> if Model.count g n > 0 then Some n else None) nodes)

let demo g =
  Model.stabilize g;
  Printf.printf "first stabilize recomputed: %s\n\n" (recomputed g);
  let step label assignment =
    Model.reset_counts g; set g assignment; Model.stabilize g;
    Printf.printf "%-28s recomputed: %s\n" label (recomputed g) in
  step "span = 400" "span=400";
  step "scatter = 0.35" "scatter=0.35";
  step "size rule = smallest" "size_rule=smallest";
  step "levels = 3" "levels=3";
  print_newline (); print_plain g

let () =
  let args = Array.to_list Sys.argv |> List.tl in
  match args with
  | [] -> prerr_endline "usage: whatif TABLE.csv [--json] [--demo] [--set name=value ...]"; exit 2
  | path :: rest ->
    let records = List.map Model.record_of_row (Csv.read_file path) in
    let g = Model.build records in
    let rec go json demo_mode = function
      | "--set" :: a :: tl -> set g a; go json demo_mode tl
      | "--json" :: tl -> go true demo_mode tl
      | "--demo" :: tl -> go json true tl
      | [] -> json, demo_mode
      | x :: _ -> failwith ("unknown argument " ^ x) in
    let json, demo_mode = go false false rest in
    if demo_mode then demo g
    else (Model.stabilize g; if json then print_json g else print_plain g)
