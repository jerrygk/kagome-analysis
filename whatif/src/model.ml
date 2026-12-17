(* The analysis as an incremental computation graph, built on Jane Street's Incremental.

   Why: the conclusions of the project rest on a chain of choices. Which records count
   for the primary sample, which size a recipe used by several papers takes, and, for
   the experiment design, the effect, the scatter, the rates and the temperature span.
   Incremental keeps every derived number as a node of a graph that depends on these
   inputs. When an input changes, stabilize recomputes only the nodes downstream of
   it. Changing the temperature span, for example, updates the furnace time and
   nothing else, whereas the costly power simulation reruns only when the design, the
   effect or the scatter changes. Each node counts its own recomputations, which makes
   the dependency structure visible. *)

module Incr = Incremental.Make ()

type record = {
  key : string; paper : string; origin : string; family : string; method_ : string;
  size_refers_to : string; size : float option; rate : float option; flags : string list;
  gives_programme : bool;
}

let field r name = try List.assoc name r with Not_found -> ""
let num s = if s = "" then None else float_of_string_opt s

let record_of_row r =
  let nonempty n = field r n <> "" in
  { key = field r "recipe_key";
    paper = (if field r "arxiv_id" <> "" then field r "arxiv_id" else field r "doi");
    origin = field r "recipe_origin"; family = field r "family"; method_ = field r "method";
    size_refers_to = field r "size_refers_to"; size = num (field r "largest_size_mm");
    rate = num (field r "slowest_rate_c_per_h");
    flags = String.split_on_char ';' (field r "checks_failed") |> List.filter (( <> ) "");
    gives_programme = List.exists nonempty
        [ "max_temperature_c"; "slowest_rate_c_per_h"; "final_temperature_c"; "hold_time_h" ] }

type size_rule = Largest | Smallest
type filter = { drop_flagged : bool; size_rule : size_rule }
type design = { n : int; low : float; high : float; levels : int }

(* The primary sample, as fixed in schema/ANALYSIS_PLAN.md and in analysis.primary_sample,
   then collapsed into distinct recipes on recipe_key. *)
let primary_sample filter records =
  let implausible = [ "rate_implausible"; "size_implausible"; "max_temperature_implausible" ] in
  let keep r =
    (r.origin = "original" || r.origin = "modified_from_cited") && r.gives_programme
    && r.family = "AV3Sb5" && r.method_ = "self_flux" && r.size_refers_to = "as_grown_crystal"
    && r.size <> None && r.rate <> None
    && not (filter.drop_flagged && List.exists (fun f -> List.mem f implausible) r.flags) in
  let groups : (string, float * float) Hashtbl.t = Hashtbl.create 16 and order = ref [] in
  List.iter (fun r ->
      if keep r then
        let rate = Option.get r.rate and size = Option.get r.size in
        match Hashtbl.find_opt groups r.key with
        | None -> Hashtbl.add groups r.key (rate, size); order := r.key :: !order
        | Some (rt, s) ->
          let s' = match filter.size_rule with Largest -> Float.max s size | Smallest -> Float.min s size in
          Hashtbl.replace groups r.key (rt, s'))
    records;
  let pairs = List.rev_map (fun k -> Hashtbl.find groups k) !order in
  Array.of_list (List.map fst pairs), Array.of_list (List.map snd pairs)

type graph = {
  records : record list Incr.Var.t; filter : filter Incr.Var.t; design : design Incr.Var.t;
  span : float Incr.Var.t; slope : float Incr.Var.t; scatter : float Incr.Var.t;
  outputs : (string * float Incr.Observer.t) list;
  counts : (string, int) Hashtbl.t;
}

let build ?(draws = 4000) records =
  let counts = Hashtbl.create 16 in
  let tick name = Hashtbl.replace counts name (1 + try Hashtbl.find counts name with Not_found -> 0) in
  let records = Incr.Var.create records
  and filter = Incr.Var.create { drop_flagged = true; size_rule = Largest }
  and design = Incr.Var.create { n = 16; low = 0.5; high = 5.; levels = 4 }
  and span = Incr.Var.create 300.
  and slope = Incr.Var.create (-0.5)
  and scatter = Incr.Var.create 0.2 in
  let primary = Incr.map2 (Incr.Var.watch filter) (Incr.Var.watch records) ~f:(fun f rs ->
      tick "primary"; primary_sample f rs) in
  let rho = Incr.map primary ~f:(fun (x, y) -> tick "rho"; Stats.spearman x y) in
  let floor = Incr.map primary ~f:(fun (x, _) -> tick "floor"; Stats.smallest_p_closed x) in
  let p_exact = Incr.map primary ~f:(fun (x, y) -> tick "p_exact"; Stats.permutation_p_exact x y) in
  let fit = Incr.map primary ~f:(fun (x, y) -> tick "exponent"; Stats.exponent x y) in
  let rates = Incr.map (Incr.Var.watch design) ~f:(fun d ->
      tick "design_rates"; Stats.design ~n:d.n ~low:d.low ~high:d.high ~levels:d.levels) in
  let days = Incr.map2 rates (Incr.Var.watch span) ~f:(fun r s -> tick "furnace_days"; Stats.furnace_days ~span:s r) in
  let design_floor = Incr.map rates ~f:(fun r -> tick "design_floor"; Stats.smallest_p_closed r) in
  let power = Incr.map3 rates (Incr.Var.watch slope) (Incr.Var.watch scatter) ~f:(fun r b s ->
      tick "power"; Stats.power ~draws ~seed:4 ~slope:b ~scatter:s r) in
  let n = Incr.map primary ~f:(fun (x, _) -> float_of_int (Array.length x)) in
  let obs name node = name, Incr.observe node in
  let outputs = [
    obs "n_primary" n; obs "rho" rho; obs "p_exact" p_exact; obs "p_floor" floor;
    obs "b" (Incr.map fit ~f:(fun s -> s.Stats.b)); obs "b_lo" (Incr.map fit ~f:(fun s -> s.Stats.lo));
    obs "b_hi" (Incr.map fit ~f:(fun s -> s.Stats.hi));
    obs "furnace_days" days; obs "design_floor" design_floor; obs "power" power ] in
  { records; filter; design; span; slope; scatter; outputs; counts }

let stabilize (_ : graph) = Incr.stabilize ()
let value g name = Incr.Observer.value_exn (List.assoc name g.outputs)
let count g name = try Hashtbl.find g.counts name with Not_found -> 0
let reset_counts g = Hashtbl.reset g.counts
