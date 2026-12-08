package org.atlas.mara;

import android.content.res.AssetManager;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.Iterator;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

final class AdvisoryClassifier {
    private final JSONObject categories;
    private final Set<String> vocabulary;
    private final Set<String> stopWords;

    private AdvisoryClassifier(JSONObject model) {
        categories = model.optJSONObject("categories");
        vocabulary = words(model.optJSONArray("vocabulary"));
        stopWords = words(model.optJSONArray("stop_words"));
    }

    static AdvisoryClassifier load(AssetManager assets) {
        try (InputStream input = assets.open("advisory-model.json");
             ByteArrayOutputStream text = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[4096];
            int count;
            while ((count = input.read(buffer)) != -1) text.write(buffer, 0, count);
            return new AdvisoryClassifier(new JSONObject(new String(text.toByteArray(), StandardCharsets.UTF_8)));
        } catch (IOException | JSONException error) {
            return new AdvisoryClassifier(new JSONObject());
        }
    }

    String suggest(String message) {
        if (categories == null) return null;
        ArrayList<String> tokens = new ArrayList<>();
        Matcher matcher = Pattern.compile("[a-z]+").matcher(message.toLowerCase(Locale.ROOT));
        while (matcher.find()) {
            String token = matcher.group();
            if (vocabulary.contains(token) && !stopWords.contains(token)) tokens.add(token);
        }
        if (new HashSet<>(tokens).size() < 2) return null;

        String bestCategory = null;
        double bestScore = Double.NEGATIVE_INFINITY;
        double runnerUp = Double.NEGATIVE_INFINITY;
        for (Iterator<String> names = categories.keys(); names.hasNext();) {
            String category = names.next();
            JSONObject model = categories.optJSONObject(category);
            JSONObject counts = model.optJSONObject("counts");
            double denominator = model.optInt("total") + vocabulary.size();
            double score = 0;
            for (String token : tokens) score += Math.log((counts.optInt(token) + 1) / denominator);
            if (score > bestScore) {
                runnerUp = bestScore;
                bestScore = score;
                bestCategory = model.optString("label");
            } else {
                runnerUp = Math.max(runnerUp, score);
            }
        }
        return bestScore - runnerUp >= Math.log(2) ? bestCategory : null;
    }

    private static Set<String> words(JSONArray array) {
        Set<String> result = new HashSet<>();
        if (array != null) {
            for (int index = 0; index < array.length(); index++) result.add(array.optString(index));
        }
        return result;
    }
}
